from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from .models import ContentPage, PageRevision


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
