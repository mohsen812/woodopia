from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
import tempfile
from django.urls import reverse

from .models import (ContentPage, PageRevision, MediaAsset, HomepageSection, ContentRevision)


class FeenetStudioDashboardAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.studio_user = User.objects.create_user(
            username="studio_test",
            email="studio_test@example.com",
            password="Test-password-482!",
            first_name="Studio",
        )
        cls.normal_user = User.objects.create_user(
            username="normal_studio_test",
            email="normal_studio_test@example.com",
            password="Test-password-482!",
        )

        cls.studio_group = Group.objects.create(
            name="FEENET Studio",
        )
        cls.studio_user.groups.add(cls.studio_group)

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(reverse("feenet_content:dashboard"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_normal_user_is_forbidden(self):
        self.client.force_login(self.normal_user)

        response = self.client.get(reverse("feenet_content:dashboard"))

        self.assertEqual(response.status_code, 403)

    def test_studio_group_member_can_open_dashboard(self):
        self.client.force_login(self.studio_user)

        response = self.client.get(reverse("feenet_content:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "مدیریت محتوای FEENET")

    def test_dashboard_displays_account_identity(self):
        self.client.force_login(self.studio_user)

        response = self.client.get(reverse("feenet_content:dashboard"))

        self.assertContains(response, "studio_test")
        self.assertContains(response, "حساب شخصی")
        self.assertNotContains(response, '<form id="workspace-avatar-form"')

    def test_pages_list_is_available_to_studio_member(self):
        self.client.force_login(self.studio_user)
        response = self.client.get(reverse("feenet_content:page_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "کتابخانه صفحات")

    def test_normal_user_cannot_access_pages(self):
        self.client.force_login(self.normal_user)
        response = self.client.get(reverse("feenet_content:page_list"))
        self.assertEqual(response.status_code, 403)

    def test_create_page_with_empty_slug_generates_slug_and_first_revision(self):
        self.client.force_login(self.studio_user)
        response = self.client.post(
            reverse("feenet_content:page_create"),
            {"title": "صفحه آزمایشی", "slug": "", "summary": "خلاصه", "body": "متن"},
        )
        self.assertRedirects(response, reverse("feenet_content:page_list"))
        page = ContentPage.objects.get(title="صفحه آزمایشی")
        self.assertTrue(page.slug)
        self.assertEqual(page.status, "draft")
        self.assertEqual(page.created_by, self.studio_user)
        self.assertEqual(page.revisions.count(), 1)
        self.assertEqual(page.revisions.get().revision_number, 1)

    def test_editing_changed_content_creates_new_revision(self):
        self.client.force_login(self.studio_user)
        page = ContentPage.objects.create(
            title="قبل", slug="before-page", body="متن قبلی",
            created_by=self.studio_user, updated_by=self.studio_user,
        )
        PageRevision.objects.create(
            page=page, revision_number=1, title=page.title, slug=page.slug,
            body=page.body, status=page.status, created_by=self.studio_user,
        )
        response = self.client.post(
            reverse("feenet_content:page_edit", args=[page.pk]),
            {"title": "بعد", "slug": "after-page", "summary": "", "body": "متن جدید",
             "seo_title": "", "seo_description": ""},
        )
        self.assertRedirects(response, reverse("feenet_content:page_list"))
        page.refresh_from_db()
        self.assertEqual(page.title, "بعد")
        self.assertEqual(page.revisions.count(), 2)
        self.assertEqual(page.revisions.get(revision_number=2).body, "متن جدید")

    def test_publish_and_archive_are_post_only_and_create_revisions(self):
        self.client.force_login(self.studio_user)
        page = ContentPage.objects.create(title="عملیاتی", slug="lifecycle-page")
        publish_url = reverse("feenet_content:page_publish", args=[page.pk])
        archive_url = reverse("feenet_content:page_archive", args=[page.pk])

        self.assertEqual(self.client.get(publish_url).status_code, 405)
        response = self.client.post(publish_url)
        self.assertRedirects(response, reverse("feenet_content:page_list"))
        page.refresh_from_db()
        self.assertEqual(page.status, "published")
        self.assertIsNotNone(page.published_at)
        self.assertEqual(page.revisions.count(), 1)

        self.assertEqual(self.client.get(archive_url).status_code, 405)
        self.client.post(archive_url)
        page.refresh_from_db()
        self.assertEqual(page.status, "archived")
        self.assertEqual(page.revisions.count(), 2)

    def test_restore_revision_preserves_history_and_creates_new_revision(self):
        self.client.force_login(self.studio_user)
        page = ContentPage.objects.create(
            title="نسخه دوم", slug="current-page", body="متن دوم", status="draft",
        )
        old_revision = PageRevision.objects.create(
            page=page, revision_number=1, title="نسخه اول", slug="first-page",
            body="متن اول", status="draft", created_by=self.studio_user,
        )
        PageRevision.objects.create(
            page=page, revision_number=2, title=page.title, slug=page.slug,
            body=page.body, status=page.status, created_by=self.studio_user,
        )

        response = self.client.post(
            reverse("feenet_content:page_restore_revision", args=[page.pk, old_revision.pk])
        )
        self.assertRedirects(
            response, reverse("feenet_content:page_revisions", args=[page.pk])
        )
        page.refresh_from_db()
        self.assertEqual(page.title, "نسخه اول")
        self.assertEqual(page.slug, "first-page")
        self.assertEqual(page.revisions.count(), 3)
        self.assertEqual(page.revisions.get(revision_number=3).title, "نسخه اول")

    def test_create_page_saves_code_fields_and_first_revision(self):
        self.client.force_login(self.studio_user)
        code = {
            "html_content": "<main>صفحه آزمایشی</main>",
            "css_content": "main { color: navy; }",
            "js_content": "document.title = 'FEENET test';",
        }
        response = self.client.post(
            reverse("feenet_content:page_create"),
            {
                "title": "صفحه دارای کد", "slug": "", "summary": "خلاصه",
                "body": "متن", "seo_title": "", "seo_description": "", **code,
            },
        )
        self.assertRedirects(response, reverse("feenet_content:page_list"))
        page = ContentPage.objects.get(title="صفحه دارای کد")
        revision = page.revisions.get(revision_number=1)
        for field, value in code.items():
            self.assertEqual(getattr(page, field), value)
            self.assertEqual(getattr(revision, field), value)

    def test_edit_page_saves_code_fields_and_revision_snapshot(self):
        self.client.force_login(self.studio_user)
        page = ContentPage.objects.create(
            title="صفحه قبل", slug="code-edit-page", created_by=self.studio_user,
        )
        PageRevision.objects.create(
            page=page, revision_number=1, title=page.title, slug=page.slug,
            status=page.status, created_by=self.studio_user,
        )
        code = {
            "html_content": "<article>نسخه ویرایش‌شده</article>",
            "css_content": "article { padding: 12px; }",
            "js_content": "console.log('edited');",
        }
        response = self.client.post(
            reverse("feenet_content:page_edit", args=[page.pk]),
            {
                "title": "صفحه بعد", "slug": page.slug, "summary": "",
                "body": "متن", "seo_title": "", "seo_description": "", **code,
            },
        )
        self.assertRedirects(response, reverse("feenet_content:page_list"))
        page.refresh_from_db()
        revision = page.revisions.get(revision_number=2)
        for field, value in code.items():
            self.assertEqual(getattr(page, field), value)
            self.assertEqual(getattr(revision, field), value)

    def test_restore_revision_restores_all_code_fields(self):
        self.client.force_login(self.studio_user)
        page = ContentPage.objects.create(
            title="صفحه فعلی", slug="code-restore-page",
            html_content="<p>فعلی</p>", css_content="p { color: red; }",
            js_content="console.log('current');",
        )
        old_code = {
            "html_content": "<section>نسخه قدیمی</section>",
            "css_content": "section { color: green; }",
            "js_content": "console.log('restored');",
        }
        old_revision = PageRevision.objects.create(
            page=page, revision_number=1, title="صفحه قدیمی",
            slug="old-code-page", status="draft", created_by=self.studio_user,
            **old_code,
        )
        PageRevision.objects.create(
            page=page, revision_number=2, title=page.title, slug=page.slug,
            status=page.status, html_content=page.html_content,
            css_content=page.css_content, js_content=page.js_content,
            created_by=self.studio_user,
        )
        response = self.client.post(
            reverse("feenet_content:page_restore_revision", args=[page.pk, old_revision.pk])
        )
        self.assertRedirects(
            response, reverse("feenet_content:page_revisions", args=[page.pk])
        )
        page.refresh_from_db()
        restored_revision = page.revisions.get(revision_number=3)
        for field, value in old_code.items():
            self.assertEqual(getattr(page, field), value)
            self.assertEqual(getattr(restored_revision, field), value)

    def test_restore_revision_is_post_only(self):
        self.client.force_login(self.studio_user)
        page = ContentPage.objects.create(title="صفحه", slug="restore-method")
        revision = PageRevision.objects.create(
            page=page, revision_number=1, title=page.title, slug=page.slug,
            status=page.status,
        )
        url = reverse(
            "feenet_content:page_restore_revision", args=[page.pk, revision.pk]
        )
        self.assertEqual(self.client.get(url).status_code, 405)



class PublicContentPageTests(TestCase):
    def test_published_page_is_public_and_renders_html_css_and_js(self):
        page = ContentPage.objects.create(
            title="صفحه عمومی آزمایشی",
            slug="public-test-page",
            status="published",
            html_content="<h1>Public page content</h1>",
            css_content="h1 { color: cyan; }",
            js_content="window.publicPageReady = true;",
        )
        response = self.client.get("/public-test-page")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Public page content")
        self.assertContains(response, "h1 { color: cyan; }")
        self.assertContains(response, "window.publicPageReady = true;")
        self.assertContains(response, page.title)

    def test_draft_page_is_not_public(self):
        ContentPage.objects.create(
            title="پیش‌نویس",
            slug="draft-public-test",
            status="draft",
        )
        self.assertEqual(self.client.get("/draft-public-test").status_code, 404)

    def test_archived_page_is_not_public(self):
        ContentPage.objects.create(
            title="صفحه بایگانی",
            slug="archived-public-test",
            status="archived",
        )
        self.assertEqual(self.client.get("/archived-public-test").status_code, 404)


class MediaLibraryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.studio_user = User.objects.create_user(
            username="media_studio_test",
            email="media_studio_test@example.com",
            password="Test-password-482!",
        )
        cls.normal_user = User.objects.create_user(
            username="media_normal_test",
            email="media_normal_test@example.com",
            password="Test-password-482!",
        )

        group = Group.objects.create(name="FEENET Studio")
        cls.studio_user.groups.add(group)

    def setUp(self):
        self.media_temp = tempfile.TemporaryDirectory()
        self.settings_override = override_settings(
            MEDIA_ROOT=self.media_temp.name
        )
        self.settings_override.enable()
        self.client.force_login(self.studio_user)

    def tearDown(self):
        self.settings_override.disable()
        self.media_temp.cleanup()

    def make_png(self):
        from io import BytesIO
        from PIL import Image

        output = BytesIO()
        image = Image.new("RGB", (2, 2), color=(20, 120, 200))
        image.save(output, format="PNG")
        return output.getvalue()

    def test_valid_png_upload_succeeds(self):
        upload = SimpleUploadedFile(
            "test-image.png",
            self.make_png(),
            content_type="image/png",
        )

        response = self.client.post(
            reverse("feenet_content:media_upload"),
            {"title": "تصویر آزمایشی", "alt_text": "تصویر تست", "file": upload},
        )

        self.assertRedirects(
            response,
            reverse("feenet_content:media_list"),
        )

        asset = MediaAsset.objects.get(title="تصویر آزمایشی")
        self.assertTrue(asset.file.name.endswith(".png"))
        self.assertTrue(asset.file.storage.exists(asset.file.name))
        self.assertEqual(asset.uploaded_by, self.studio_user)

    def test_valid_pdf_upload_succeeds(self):
        upload = SimpleUploadedFile(
            "test-document.pdf",
            b"%PDF-1.4\nFEENET test document",
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("feenet_content:media_upload"),
            {"title": "سند آزمایشی", "file": upload},
        )

        self.assertRedirects(
            response,
            reverse("feenet_content:media_list"),
        )

        asset = MediaAsset.objects.get(title="سند آزمایشی")
        self.assertTrue(asset.file.name.endswith(".pdf"))

    def test_disallowed_extension_is_rejected(self):
        upload = SimpleUploadedFile(
            "malicious.html",
            b"<script>alert(1)</script>",
            content_type="text/html",
        )

        response = self.client.post(
            reverse("feenet_content:media_upload"),
            {"title": "فایل غیرمجاز", "file": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            MediaAsset.objects.filter(title="فایل غیرمجاز").exists()
        )
        self.assertContains(response, "فقط تصاویر")

    def test_corrupt_image_is_rejected(self):
        upload = SimpleUploadedFile(
            "broken.png",
            b"this is not a valid image",
            content_type="image/png",
        )

        response = self.client.post(
            reverse("feenet_content:media_upload"),
            {"title": "تصویر خراب", "file": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            MediaAsset.objects.filter(title="تصویر خراب").exists()
        )
        self.assertContains(response, "تصویر معتبر")

    def test_file_larger_than_ten_mb_is_rejected(self):
        upload = SimpleUploadedFile(
            "large.pdf",
            b"%PDF-" + (b"x" * (10 * 1024 * 1024 + 1)),
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("feenet_content:media_upload"),
            {"title": "فایل بزرگ", "file": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            MediaAsset.objects.filter(title="فایل بزرگ").exists()
        )
        self.assertContains(response, "۱۰ مگابایت")

    def test_normal_user_cannot_access_media_library(self):
        self.client.force_login(self.normal_user)

        urls = [
            reverse("feenet_content:media_list"),
            reverse("feenet_content:media_upload"),
        ]

        for url in urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 403)

    def test_media_library_page_renders_uploaded_asset(self):
        upload = SimpleUploadedFile(
            "library-test.png",
            self.make_png(),
            content_type="image/png",
        )

        self.client.post(
            reverse("feenet_content:media_upload"),
            {"title": "رسانه کتابخانه", "file": upload},
        )

        response = self.client.get(
            reverse("feenet_content:media_list")
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "رسانه کتابخانه")
        self.assertContains(response, "کتابخانه رسانه")
        self.assertEqual(len(response.context["media_assets"]), 1)
        self.assertTrue(response.context["media_assets"][0].is_image)

    def test_registered_media_is_served_when_debug_is_disabled(self):
        image_bytes = self.make_png()
        upload = SimpleUploadedFile(
            "public-library-test.png",
            image_bytes,
            content_type="image/png",
        )

        upload_response = self.client.post(
            reverse("feenet_content:media_upload"),
            {"title": "رسانه عمومی", "file": upload},
        )
        self.assertEqual(upload_response.status_code, 302)

        asset = MediaAsset.objects.get(title="رسانه عمومی")

        with override_settings(DEBUG=False):
            response = self.client.get(
                reverse(
                    "public_media_asset",
                    kwargs={"file_path": asset.file.name},
                )
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(b"".join(response.streaming_content), image_bytes)

    def test_unregistered_media_path_returns_404(self):
        with override_settings(DEBUG=False):
            response = self.client.get(
                reverse(
                    "public_media_asset",
                    kwargs={
                        "file_path": (
                            "feenet_content/media/2026/11/not-registered.png"
                        )
                    },
                )
            )

        self.assertEqual(response.status_code, 404)

    def test_non_library_media_path_returns_404(self):
        with override_settings(DEBUG=False):
            response = self.client.get(
                reverse(
                    "public_media_asset",
                    kwargs={"file_path": "users/avatar.png"},
                )
            )

        self.assertEqual(response.status_code, 404)


class HomepageStatsWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.studio_user = User.objects.create_user(
            username="homepage_stats_studio",
            email="homepage_stats_studio@example.com",
            password="Test-password-482!",
        )
        group = Group.objects.create(name="FEENET Studio")
        cls.studio_user.groups.add(group)

    def setUp(self):
        self.client.force_login(self.studio_user)

    def save_stats(self, project_count, designer_count):
        return self.client.post(
            reverse("feenet_content:stats_manage"),
            {
                "project_count": str(project_count),
                "designer_count": str(designer_count),
            },
        )

    def publish_stats(self):
        return self.client.post(reverse("feenet_content:stats_publish"))

    def get_public_stats(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        return response.context

    def test_get_does_not_create_section_and_public_page_uses_defaults(self):
        response = self.client.get(reverse("feenet_content:stats_manage"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            HomepageSection.objects.filter(section_key="homepage_stats").exists()
        )

        public_context = self.get_public_stats()
        self.assertEqual(public_context["project_count"], 1248)
        self.assertEqual(public_context["designer_count"], 2)

    def test_draft_is_not_public_until_explicitly_published(self):
        response = self.save_stats(1500, 8)
        self.assertEqual(response.status_code, 302)

        section = HomepageSection.objects.get(section_key="homepage_stats")
        self.assertFalse(section.is_published)
        self.assertEqual(section.revisions.count(), 1)
        self.assertFalse(section.revisions.get().is_published)

        public_context = self.get_public_stats()
        self.assertEqual(public_context["project_count"], 1248)
        self.assertEqual(public_context["designer_count"], 2)

        response = self.publish_stats()
        self.assertEqual(response.status_code, 302)

        section.refresh_from_db()
        self.assertTrue(section.is_published)
        self.assertIsNotNone(section.published_at)
        self.assertEqual(section.revisions.count(), 2)
        self.assertTrue(
            section.revisions.get(revision_number=2).is_published
        )

        public_context = self.get_public_stats()
        self.assertEqual(public_context["project_count"], 1500)
        self.assertEqual(public_context["designer_count"], 8)

    def test_saving_new_draft_does_not_change_published_public_stats(self):
        self.save_stats(2000, 9)
        self.publish_stats()

        self.save_stats(3000, 10)

        section = HomepageSection.objects.get(section_key="homepage_stats")
        section.refresh_from_db()

        self.assertTrue(section.is_published)
        self.assertEqual(section.content["project_count"], 3000)
        self.assertEqual(section.content["designer_count"], 10)

        latest_published = section.revisions.filter(
            is_published=True
        ).order_by("-revision_number").first()
        self.assertEqual(latest_published.content["project_count"], 2000)
        self.assertEqual(latest_published.content["designer_count"], 9)

        public_context = self.get_public_stats()
        self.assertEqual(public_context["project_count"], 2000)
        self.assertEqual(public_context["designer_count"], 9)

    def test_restore_published_revision_creates_draft_without_changing_live_data(self):
        self.save_stats(4100, 11)
        self.publish_stats()

        section = HomepageSection.objects.get(section_key="homepage_stats")
        published_revision = section.revisions.filter(
            is_published=True
        ).first()

        self.save_stats(4200, 12)

        response = self.client.post(
            reverse(
                "feenet_content:stats_restore_revision",
                args=[published_revision.pk],
            )
        )
        self.assertEqual(response.status_code, 302)

        section.refresh_from_db()
        self.assertTrue(section.is_published)
        self.assertEqual(section.content["project_count"], 4100)
        self.assertEqual(section.content["designer_count"], 11)

        restored_revision = section.revisions.order_by(
            "-revision_number"
        ).first()
        self.assertFalse(restored_revision.is_published)
        self.assertEqual(restored_revision.content["project_count"], 4100)

        public_context = self.get_public_stats()
        self.assertEqual(public_context["project_count"], 4100)
        self.assertEqual(public_context["designer_count"], 11)

    def test_invalid_draft_cannot_be_published(self):
        section = HomepageSection.objects.create(
            section_key="homepage_stats",
            title="آمار صفحه اصلی",
            section_type="custom",
            content={
                "project_count": "invalid",
                "designer_count": 2,
            },
            is_enabled=True,
            is_published=False,
            created_by=self.studio_user,
            updated_by=self.studio_user,
        )

        response = self.publish_stats()
        self.assertEqual(response.status_code, 302)

        section.refresh_from_db()
        self.assertFalse(section.is_published)
        self.assertIsNone(section.published_at)
        self.assertEqual(section.revisions.count(), 0)

        public_context = self.get_public_stats()
        self.assertEqual(public_context["project_count"], 1248)
        self.assertEqual(public_context["designer_count"], 2)


class HomepageHeroWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.studio_user = User.objects.create_user(
            username="homepage_hero_studio",
            email="homepage_hero_studio@example.com",
            password="Test-password-482!",
        )
        group = Group.objects.create(name="FEENET Studio")
        cls.studio_user.groups.add(group)

    def setUp(self):
        self.client.force_login(self.studio_user)

    def hero_data(self, suffix="A"):
        return {
            "kicker": "TEST ECOSYSTEM " + suffix,
            "heading_first": "ساخت محصول " + suffix,
            "heading_second": "از ایده تا واقعیت " + suffix,
            "description": "توضیحات آزمایشی نسخه " + suffix,
            "primary_label": "شروع کنید " + suffix,
            "primary_url": "/workspace/",
            "secondary_label": "اطلاعات بیشتر " + suffix,
            "secondary_url": "#about",
            "image_asset": "",
            "image_alt": "تصویر آزمایشی " + suffix,
        }

    def save_hero(self, suffix="A"):
        return self.client.post(
            reverse("feenet_content:hero_manage"),
            self.hero_data(suffix),
        )

    def publish_hero(self):
        return self.client.post(
            reverse("feenet_content:hero_publish")
        )

    def get_public_hero(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        return response.context

    def test_get_does_not_create_hero_section(self):
        response = self.client.get(
            reverse("feenet_content:hero_manage")
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            HomepageSection.objects.filter(section_key="hero").exists()
        )

        public_context = self.get_public_hero()
        self.assertEqual(
            public_context["hero_kicker"],
            "THE MAKING ECOSYSTEM",
        )
        self.assertEqual(
            public_context["hero_heading_first"],
            "ساخت محصول",
        )

    def test_draft_is_not_public_until_explicitly_published(self):
        response = self.save_hero("A")
        self.assertEqual(response.status_code, 302)

        section = HomepageSection.objects.get(section_key="hero")
        self.assertFalse(section.is_published)
        self.assertEqual(section.revisions.count(), 1)
        self.assertFalse(section.revisions.get().is_published)

        public_context = self.get_public_hero()
        self.assertEqual(
            public_context["hero_kicker"],
            "THE MAKING ECOSYSTEM",
        )

        response = self.publish_hero()
        self.assertEqual(response.status_code, 302)

        section.refresh_from_db()
        self.assertTrue(section.is_published)
        self.assertIsNotNone(section.published_at)

        published_revision = section.revisions.filter(
            is_published=True
        ).latest("revision_number")
        self.assertEqual(
            published_revision.content["kicker"],
            "TEST ECOSYSTEM A",
        )

        public_context = self.get_public_hero()
        self.assertEqual(
            public_context["hero_kicker"],
            "TEST ECOSYSTEM A",
        )
        self.assertEqual(
            public_context["hero_heading_first"],
            "ساخت محصول A",
        )

    def test_saving_new_draft_does_not_change_published_hero(self):
        self.save_hero("A")
        self.publish_hero()

        self.save_hero("B")

        section = HomepageSection.objects.get(section_key="hero")
        section.refresh_from_db()

        self.assertTrue(section.is_published)
        self.assertEqual(
            section.content["kicker"],
            "TEST ECOSYSTEM B",
        )

        latest_published = section.revisions.filter(
            is_published=True
        ).latest("revision_number")
        self.assertEqual(
            latest_published.content["kicker"],
            "TEST ECOSYSTEM A",
        )

        public_context = self.get_public_hero()
        self.assertEqual(
            public_context["hero_kicker"],
            "TEST ECOSYSTEM A",
        )

    def test_restore_creates_draft_without_changing_published_hero(self):
        self.save_hero("A")
        self.publish_hero()

        section = HomepageSection.objects.get(section_key="hero")
        revision_a = section.revisions.filter(
            is_published=True
        ).latest("revision_number")

        self.save_hero("B")
        self.publish_hero()

        response = self.client.post(
            reverse(
                "feenet_content:hero_restore_revision",
                args=[revision_a.pk],
            )
        )
        self.assertEqual(response.status_code, 302)

        section.refresh_from_db()
        self.assertTrue(section.is_published)
        self.assertEqual(
            section.content["kicker"],
            "TEST ECOSYSTEM A",
        )

        latest_revision = section.revisions.latest("revision_number")
        self.assertFalse(latest_revision.is_published)
        self.assertEqual(
            latest_revision.content["kicker"],
            "TEST ECOSYSTEM A",
        )

        latest_published = section.revisions.filter(
            is_published=True
        ).latest("revision_number")
        self.assertEqual(
            latest_published.content["kicker"],
            "TEST ECOSYSTEM B",
        )

        public_context = self.get_public_hero()
        self.assertEqual(
            public_context["hero_kicker"],
            "TEST ECOSYSTEM B",
        )

    def test_invalid_hero_draft_cannot_be_published(self):
        invalid_data = self.hero_data("INVALID")
        invalid_data["primary_url"] = "javascript:alert(1)"

        section = HomepageSection.objects.create(
            section_key="hero",
            title="بخش آغازین Hero",
            section_type="hero",
            content=invalid_data,
            is_enabled=True,
            is_published=False,
            created_by=self.studio_user,
            updated_by=self.studio_user,
        )

        response = self.publish_hero()
        self.assertEqual(response.status_code, 302)

        section.refresh_from_db()
        self.assertFalse(section.is_published)
        self.assertIsNone(section.published_at)
        self.assertEqual(section.revisions.count(), 0)

        public_context = self.get_public_hero()
        self.assertEqual(
            public_context["hero_kicker"],
            "THE MAKING ECOSYSTEM",
        )

    def test_hero_revisions_page_is_accessible(self):
        self.save_hero("A")

        response = self.client.get(
            reverse("feenet_content:hero_revisions")
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["revisions"]), 1)

class HeaderFormTests(TestCase):
    def setUp(self):
        from .forms import SiteHeaderForm, HeaderMenuItemForm
        self.SiteHeaderForm = SiteHeaderForm
        self.HeaderMenuItemForm = HeaderMenuItemForm

    def valid_header_data(self):
        return {
            "brand_title": "FEENET",
            "beta_enabled": "on",
            "beta_label": "نسخه بتا",
            "login_label": "ورود / ثبت‌نام",
            "login_url": "/users/login/",
            "mobile_menu_enabled": "on",
            "mobile_menu_label": "باز کردن منو",
        }

    def test_valid_header_settings_are_accepted(self):
        form = self.SiteHeaderForm(data=self.valid_header_data())
        self.assertTrue(form.is_valid(), form.errors)

    def test_enabled_beta_requires_label(self):
        data = self.valid_header_data()
        data["beta_label"] = ""

        form = self.SiteHeaderForm(data=data)

        self.assertFalse(form.is_valid())
        self.assertIn("beta_label", form.errors)

    def test_enabled_mobile_menu_requires_accessible_label(self):
        data = self.valid_header_data()
        data["mobile_menu_label"] = ""

        form = self.SiteHeaderForm(data=data)

        self.assertFalse(form.is_valid())
        self.assertIn("mobile_menu_label", form.errors)

    def test_unsafe_login_url_is_rejected(self):
        data = self.valid_header_data()
        data["login_url"] = "javascript:alert(1)"

        form = self.SiteHeaderForm(data=data)

        self.assertFalse(form.is_valid())
        self.assertIn("login_url", form.errors)

    def test_internal_and_external_login_urls_are_accepted(self):
        for url in ("/users/login/", "#login", "https://example.com/login"):
            data = self.valid_header_data()
            data["login_url"] = url
            form = self.SiteHeaderForm(data=data)
            self.assertTrue(form.is_valid(), "{}: {}".format(url, form.errors))

    def test_menu_item_with_url_is_accepted(self):
        form = self.HeaderMenuItemForm(data={
            "title": "خانه",
            "url": "/",
            "sort_order": "0",
            "is_active": "on",
        })

        self.assertTrue(form.is_valid(), form.errors)

    def test_menu_item_with_published_page_is_accepted(self):
        page = ContentPage.objects.create(
            title="صفحه آزمایشی",
            slug="header-form-test-page",
            status="published",
        )
        form = self.HeaderMenuItemForm(data={
            "title": "صفحه آزمایشی",
            "page": str(page.pk),
            "sort_order": "1",
            "is_active": "on",
        })

        self.assertTrue(form.is_valid(), form.errors)

    def test_menu_item_without_destination_is_rejected(self):
        form = self.HeaderMenuItemForm(data={
            "title": "لینک بدون مقصد",
            "sort_order": "0",
        })

        self.assertFalse(form.is_valid())

    def test_menu_item_cannot_have_url_and_page_together(self):
        page = ContentPage.objects.create(
            title="صفحه آزمایشی دوم",
            slug="header-form-test-page-two",
            status="published",
        )
        form = self.HeaderMenuItemForm(data={
            "title": "لینک دو مقصدی",
            "url": "/about/",
            "page": str(page.pk),
            "sort_order": "0",
        })

        self.assertFalse(form.is_valid())

    def test_unsafe_menu_url_is_rejected(self):
        form = self.HeaderMenuItemForm(data={
            "title": "لینک ناامن",
            "url": "javascript:alert(1)",
            "sort_order": "0",
        })

        self.assertFalse(form.is_valid())
        self.assertIn("url", form.errors)
