import io
import os
import tempfile
from unittest.mock import patch

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.urls import reverse
from django.test import TestCase

from organizations.models import Membership, Organization, OrganizationRole
from .services import can_manage_member_page


User = get_user_model()


class MemberPagePermissionTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="member_page_user",
            email="member_page@example.com",
            password="Test-password-482!",
        )

    def create_membership(self, organization_type, role_name, status="active"):
        organization = Organization.objects.create(
            name="{} Test Organization".format(organization_type),
            organization_type=organization_type,
            status="active",
            owner=self.user,
        )

        role = OrganizationRole.objects.create(
            name=role_name,
            organization_type=organization_type,
        )

        return Membership.objects.create(
            user=self.user,
            organization=organization,
            role_fk=role,
            status=status,
        )

    def test_designer_membership_can_manage_page(self):
        membership = self.create_membership("designer", "designer")
        self.assertTrue(can_manage_member_page(membership))

    def test_workshop_membership_can_manage_page(self):
        membership = self.create_membership("workshop", "member")
        self.assertTrue(can_manage_member_page(membership))

    def test_consultant_membership_can_manage_page(self):
        membership = self.create_membership("company", "consultant")
        self.assertTrue(can_manage_member_page(membership))

    def test_customer_membership_cannot_manage_page(self):
        membership = self.create_membership("customer", "owner")
        self.assertFalse(can_manage_member_page(membership))

    def test_inactive_eligible_membership_cannot_manage_page(self):
        membership = self.create_membership(
            "designer",
            "designer",
            status="inactive",
        )
        self.assertFalse(can_manage_member_page(membership))

    def test_none_membership_cannot_manage_page(self):
        self.assertFalse(can_manage_member_page(None))

    def test_consultant_role_in_company_organization_is_allowed(self):
        membership = self.create_membership("company", "consultant")
        self.assertEqual(
            membership.organization.organization_type,
            "company",
        )
        self.assertTrue(can_manage_member_page(membership))


from django.conf import settings
from django.test import Client, override_settings
from workspace.services import ACTIVE_MEMBERSHIP_SESSION_KEY
from .models import MemberPage, MemberPageAsset, MemberPageLink


class MemberPageManageAPITests(TestCase):

    def setUp(self):
        middleware = [
            item for item in settings.MIDDLEWARE
            if item != "operations.middleware.UserPresenceMiddleware"
        ]
        self.middleware_override = override_settings(
            MIDDLEWARE=middleware
        )
        self.middleware_override.enable()
        self.addCleanup(self.middleware_override.disable)

        self.user = User.objects.create_user(
            username="member_page_api_user",
            email="member_page_api@example.com",
            password="Test-password-482!",
        )
        self.client = Client()
        self.client.force_login(self.user)
        self.url = "/api/member-pages/"

    def create_membership(self, organization_type, role_name):
        organization = Organization.objects.create(
            name="{} API Organization".format(organization_type),
            organization_type=organization_type,
            status="active",
            owner=self.user,
        )
        role = OrganizationRole.objects.create(
            name=role_name,
            organization_type=organization_type,
        )
        return Membership.objects.create(
            user=self.user,
            organization=organization,
            role_fk=role,
            status="active",
        )

    def select_membership(self, membership):
        session = self.client.session
        session[ACTIVE_MEMBERSHIP_SESSION_KEY] = membership.pk
        session.save()

    def test_get_without_selected_membership_is_forbidden(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_customer_membership_is_forbidden(self):
        membership = self.create_membership("customer", "owner")
        self.select_membership(membership)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_put_rechecks_workspace_permission_after_membership_lock(self):
        membership = self.create_membership("designer", "designer")
        self.select_membership(membership)

        page = MemberPage.objects.create(
            membership=membership,
            slug="permission-recheck-page",
            display_name="Original Name",
        )

        with patch("member_pages.views.can_manage_member_page", return_value=False):
            response = self.client.put(
                self.url,
                data={
                    "slug": "changed-permission-page",
                    "display_name": "Changed Name",
                },
                content_type="application/json",
            )

        self.assertEqual(response.status_code, 403)

        page.refresh_from_db()
        self.assertEqual(page.slug, "permission-recheck-page")
        self.assertEqual(page.display_name, "Original Name")

    def test_eligible_workspaces_can_create_draft(self):
        cases = [
            ("designer", "designer", "designer-page"),
            ("workshop", "member", "workshop-page"),
            ("company", "consultant", "consultant-page"),
        ]

        for organization_type, role_name, slug in cases:
            with self.subTest(workspace=organization_type):
                membership = self.create_membership(
                    organization_type,
                    role_name,
                )
                self.select_membership(membership)

                response = self.client.put(
                    self.url,
                    data={
                        "slug": slug,
                        "display_name": "Test Page",
                        "template_config": {"theme": "light"},
                    },
                    content_type="application/json",
                )

                self.assertEqual(response.status_code, 200)
                self.assertTrue(
                    MemberPage.objects.filter(
                        membership=membership,
                        slug=slug,
                        status="draft",
                    ).exists()
                )
                self.assertEqual(
                    response.json()["page"]["template_config"],
                    {"theme": "light"},
                )

    def test_page_is_scoped_to_selected_membership(self):
        first = self.create_membership("designer", "designer")
        second = self.create_membership("workshop", "member")

        MemberPage.objects.create(
            membership=first,
            slug="first-page",
        )
        MemberPage.objects.create(
            membership=second,
            slug="second-page",
        )

        self.select_membership(first)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["page"]["slug"], "first-page")

        self.select_membership(second)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["page"]["slug"], "second-page")

    def test_membership_id_in_request_cannot_change_scope(self):
        first = self.create_membership("designer", "designer")
        second = self.create_membership("workshop", "member")

        MemberPage.objects.create(
            membership=second,
            slug="other-page",
        )

        self.select_membership(first)
        response = self.client.get(
            self.url,
            {"membership_id": second.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["has_page"])


    def test_get_does_not_expose_custom_javascript_fields(self):
        membership = self.create_membership("designer", "designer")
        self.select_membership(membership)

        MemberPage.objects.create(
            membership=membership,
            slug="api-js-hidden",
            js_content="EXISTING_JS_DATA_SENTINEL",
            js_enabled=True,
        )

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        page_data = response.json()["page"]
        self.assertNotIn("js_content", page_data)
        self.assertNotIn("js_enabled", page_data)

    def test_put_rejects_custom_javascript_fields_without_changing_stored_data(self):
        membership = self.create_membership("designer", "designer")
        self.select_membership(membership)

        page = MemberPage.objects.create(
            membership=membership,
            slug="api-js-protected",
            js_content="PRESERVE_EXISTING_JS_DATA",
            js_enabled=True,
        )

        for field, value in (
            ("js_content", "NEW_JS_DATA"),
            ("js_enabled", False),
        ):
            with self.subTest(field=field):
                response = self.client.put(
                    self.url,
                    data={field: value},
                    content_type="application/json",
                )

                self.assertEqual(response.status_code, 400)

                page.refresh_from_db()
                self.assertEqual(
                    page.js_content,
                    "PRESERVE_EXISTING_JS_DATA",
                )
                self.assertTrue(page.js_enabled)


    def test_link_crud_and_validation(self):
        membership = self.create_membership("designer", "designer")
        self.select_membership(membership)
        MemberPage.objects.create(
            membership=membership,
            slug="link-crud-page",
            display_name="Link CRUD",
        )

        create = self.client.post(
            self.url + "links/",
            data={
                "link_type": "instagram",
                "title": "Instagram",
                "url": "https://instagram.com/example",
                "sort_order": 2,
            },
            content_type="application/json",
        )
        self.assertEqual(create.status_code, 201)
        link_id = create.json()["link"]["id"]

        listing = self.client.get(self.url + "links/")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.json()["links"]), 1)

        update = self.client.patch(
            "{}links/{}/".format(self.url, link_id),
            data={"title": "Instagram profile", "is_enabled": False},
            content_type="application/json",
        )
        self.assertEqual(update.status_code, 200)
        self.assertEqual(update.json()["link"]["title"], "Instagram profile")
        self.assertFalse(update.json()["link"]["is_enabled"])

        invalid = self.client.post(
            self.url + "links/",
            data={
                "link_type": "instagram",
                "title": "Unsafe URL",
                "url": "javascript:alert(1)",
            },
            content_type="application/json",
        )
        self.assertEqual(invalid.status_code, 400)

        delete = self.client.delete(
            "{}links/{}/".format(self.url, link_id)
        )
        self.assertEqual(delete.status_code, 200)
        self.assertFalse(
            MemberPageLink.objects.filter(pk=link_id).exists()
        )

    def test_link_api_is_scoped_to_selected_membership(self):
        first = self.create_membership("designer", "designer")
        second = self.create_membership("workshop", "member")
        first_page = MemberPage.objects.create(
            membership=first, slug="first-link-page"
        )
        second_page = MemberPage.objects.create(
            membership=second, slug="second-link-page"
        )
        foreign_link = MemberPageLink.objects.create(
            page=second_page,
            title="Foreign",
            url="https://example.com",
        )
        self.select_membership(first)

        response = self.client.delete(
            "{}links/{}/".format(self.url, foreign_link.pk)
        )
        self.assertEqual(response.status_code, 404)
        self.assertTrue(
            MemberPageLink.objects.filter(pk=foreign_link.pk).exists()
        )

    def test_published_page_rejects_link_mutations(self):
        membership = self.create_membership("designer", "designer")
        self.select_membership(membership)
        page = MemberPage.objects.create(
            membership=membership,
            slug="published-link-page",
            status="published",
        )
        link = MemberPageLink.objects.create(
            page=page,
            title="Existing",
            url="https://example.com",
        )

        create = self.client.post(
            self.url + "links/",
            data={"title": "New", "url": "https://example.org"},
            content_type="application/json",
        )
        update = self.client.patch(
            "{}links/{}/".format(self.url, link.pk),
            data={"title": "Changed"},
            content_type="application/json",
        )
        delete = self.client.delete(
            "{}links/{}/".format(self.url, link.pk)
        )

        self.assertEqual(create.status_code, 409)
        self.assertEqual(update.status_code, 409)
        self.assertEqual(delete.status_code, 409)
        link.refresh_from_db()
        self.assertEqual(link.title, "Existing")

    def test_publish_and_disable_page(self):
        membership = self.create_membership("designer", "designer")
        self.select_membership(membership)
        page = MemberPage.objects.create(
            membership=membership,
            slug="publish-disable-page",
            display_name="Publish Test",
        )

        publish = self.client.post(self.url + "publish/")
        self.assertEqual(publish.status_code, 200)
        self.assertEqual(publish.json()["page"]["status"], "published")

        page.refresh_from_db()
        self.assertIsNotNone(page.published_at)

        publish_again = self.client.post(self.url + "publish/")
        self.assertEqual(publish_again.status_code, 200)
        self.assertEqual(
            publish_again.json()["page"]["status"], "published"
        )

        disable = self.client.post(self.url + "disable/")
        self.assertEqual(disable.status_code, 200)
        self.assertEqual(disable.json()["page"]["status"], "disabled")

        disable_again = self.client.post(self.url + "disable/")
        self.assertEqual(disable_again.status_code, 409)


    def test_put_sanitizes_custom_html_and_css(self):
        membership = self.create_membership("designer", "designer")
        self.select_membership(membership)

        response = self.client.put(
            self.url,
            data={
                "slug": "sanitized-custom-content",
                "html_content": '<script>alert(1)</script><p onclick="alert(2)">سلام</p>',
                "css_content": "color: red; background-image: url(https://evil.test/x); position: fixed;",
                "html_enabled": True,
                "css_enabled": True,
            },
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        page = response.json()["page"]
        self.assertNotIn("<script", page["html_content"].lower())
        self.assertNotIn("onclick", page["html_content"].lower())
        self.assertIn("<p>سلام</p>", page["html_content"])
        self.assertIn("color: red", page["css_content"])
        self.assertNotIn("url(", page["css_content"].lower())
        self.assertNotIn("position", page["css_content"].lower())

    def test_put_rejects_oversized_custom_html_and_css(self):
        membership = self.create_membership("designer", "designer")
        self.select_membership(membership)

        for field, value in (
            ("html_content", "x" * 50001),
            ("css_content", "x" * 20001),
        ):
            with self.subTest(field=field):
                response = self.client.put(
                    self.url,
                    data={"slug": "oversized-custom-content", field: value},
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)

class MemberPagePublicViewTests(TestCase):

    def setUp(self):
        middleware = [
            item for item in settings.MIDDLEWARE
            if item != "operations.middleware.UserPresenceMiddleware"
        ]
        self.middleware_override = override_settings(
            MIDDLEWARE=middleware
        )
        self.middleware_override.enable()
        self.addCleanup(self.middleware_override.disable)

        self.user = User.objects.create_user(
            username="member_page_public_user",
            email="member_page_public@example.com",
            password="Test-password-482!",
        )

        organization = Organization.objects.create(
            name="Public Test Studio",
            organization_type="designer",
            status="active",
            owner=self.user,
        )
        role = OrganizationRole.objects.create(
            name="designer",
            organization_type="designer",
        )
        membership = Membership.objects.create(
            user=self.user,
            organization=organization,
            role_fk=role,
            status="active",
        )

        self.page = MemberPage.objects.create(
            membership=membership,
            slug="public-test-studio",
            status="published",
            display_name="Public Test Studio",
            headline="Architecture and Design",
            intro="A public profile introduction.",
            js_content="PUBLIC_MEMBER_PAGE_JS_SENTINEL",
        )

    def test_published_page_works_with_and_without_trailing_slash(self):
        for url in ("/public-test-studio", "/public-test-studio/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Public Test Studio")
                self.assertContains(response, "Architecture and Design")

    def test_custom_javascript_is_not_rendered(self):
        response = self.client.get("/public-test-studio")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response,
            "PUBLIC_MEMBER_PAGE_JS_SENTINEL",
        )

    def test_draft_page_returns_404(self):
        self.page.status = "draft"
        self.page.save(update_fields=["status"])

        response = self.client.get("/public-test-studio")
        self.assertEqual(response.status_code, 404)

    def test_disabled_page_shows_temporary_disabled_message(self):
        self.page.status = "disabled"
        self.page.save(update_fields=["status"])

        response = self.client.get("/public-test-studio")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "صفحه موقتاً غیرفعال است")
        self.assertNotContains(response, "Architecture and Design")

    def test_unknown_slug_returns_404_when_cms_page_does_not_exist(self):
        response = self.client.get("/no-such-member-page")
        self.assertEqual(response.status_code, 404)


    def test_missing_member_page_slug_falls_back_to_published_cms_page(self):
        from feenet_content.models import ContentPage

        ContentPage.objects.create(
            title="CMS Fallback Test Page",
            slug="cms-fallback-test",
            status="published",
            body="CMS fallback content is working.",
        )

        response = self.client.get("/cms-fallback-test")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CMS Fallback Test Page")

    def test_public_page_renders_only_sanitized_custom_content(self):
        self.page.html_enabled = True
        self.page.css_enabled = True
        self.page.html_content = (
            '<script>PUBLIC_SCRIPT_SENTINEL</script>'
            '<p onclick="alert(1)">PUBLIC_SAFE_HTML</p>'
        )
        self.page.css_content = (
            "color: red; background-image: url(https://evil.test/x);"
        )
        self.page.save()

        response = self.client.get("/public-test-studio")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "PUBLIC_SAFE_HTML")
        self.assertNotContains(response, "PUBLIC_SCRIPT_SENTINEL")
        self.assertNotContains(response, "onclick")
        self.assertNotContains(response, "url(")
        self.assertContains(response, ".mp-custom-content")
        self.assertContains(response, "color: red")

    def test_disabled_custom_html_and_css_are_not_rendered(self):
        self.page.html_content = "<p>DISABLED_HTML_SENTINEL</p>"
        self.page.css_content = "color: red;"
        self.page.html_enabled = False
        self.page.css_enabled = False
        self.page.save()

        response = self.client.get("/public-test-studio")

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "DISABLED_HTML_SENTINEL")
        self.assertNotContains(response, ".mp-custom-content")

    def _create_media_files(self):
        self.page.logo.save(
            "logo.png",
            ContentFile(b"logo-test-content"),
            save=True,
        )
        self.page.resume.save(
            "resume.pdf",
            ContentFile(b"%PDF-resume-test-content"),
            save=True,
        )
        asset = MemberPageAsset.objects.create(
            page=self.page,
            file=ContentFile(b"%PDF-asset-test-content", name="asset.pdf"),
            original_name="asset.pdf",
            content_type="application/pdf",
            size_bytes=24,
        )

        return [
            (self.page.logo.name, b"logo-test-content", "image/png"),
            (self.page.resume.name, b"%PDF-resume-test-content", "application/pdf"),
            (asset.file.name, b"%PDF-asset-test-content", "application/pdf"),
        ]

    def test_published_logo_resume_and_asset_are_accessible(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                files = self._create_media_files()

                for file_path, expected_content, expected_type in files:
                    with self.subTest(file_path=file_path):
                        url = reverse(
                            "public_member_media",
                            kwargs={"file_path": file_path},
                        )
                        response = self.client.get(url)

                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response["Content-Type"], expected_type)
                        self.assertEqual(
                            response["X-Content-Type-Options"],
                            "nosniff",
                        )
                        self.assertEqual(
                            b"".join(response.streaming_content),
                            expected_content,
                        )

    def test_media_is_not_accessible_for_draft_or_disabled_pages(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                files = self._create_media_files()

                for page_status in ("draft", "disabled"):
                    self.page.status = page_status
                    self.page.save(update_fields=["status"])

                    for file_path, _, _ in files:
                        with self.subTest(
                            page_status=page_status,
                            file_path=file_path,
                        ):
                            url = reverse(
                                "public_member_media",
                                kwargs={"file_path": file_path},
                            )
                            response = self.client.get(url)
                            self.assertEqual(response.status_code, 404)

    def test_unknown_member_media_file_returns_404(self):
        response = self.client.get(
            reverse(
                "public_member_media",
                kwargs={
                    "file_path": "member_pages/999/assets/unknown.pdf",
                },
            )
        )
        self.assertEqual(response.status_code, 404)



class MemberPageFilesAPITests(TestCase):

    def setUp(self):
        middleware = [
            item for item in settings.MIDDLEWARE
            if item != "operations.middleware.UserPresenceMiddleware"
        ]
        self.middleware_override = override_settings(
            MIDDLEWARE=middleware
        )
        self.middleware_override.enable()
        self.addCleanup(self.middleware_override.disable)

        self.media_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.media_directory.cleanup)
        self.media_override = override_settings(
            MEDIA_ROOT=self.media_directory.name
        )
        self.media_override.enable()
        self.addCleanup(self.media_override.disable)

        self.user = User.objects.create_user(
            username="member_page_files_user",
            email="member_page_files@example.com",
            password="Test-password-482!",
        )
        self.client = Client()
        self.client.force_login(self.user)

        organization = Organization.objects.create(
            name="Member Page Files Studio",
            organization_type="designer",
            status="active",
            owner=self.user,
        )
        role = OrganizationRole.objects.create(
            name="designer",
            organization_type="designer",
        )
        self.membership = Membership.objects.create(
            user=self.user,
            organization=organization,
            role_fk=role,
            status="active",
        )

        session = self.client.session
        session[ACTIVE_MEMBERSHIP_SESSION_KEY] = self.membership.pk
        session.save()

        self.page = MemberPage.objects.create(
            membership=self.membership,
            slug="member-page-files-test",
            status="draft",
        )
        self.url = "/api/member-pages/files/"

    def make_image_upload(self, name="test.png", image_format="PNG"):
        output = io.BytesIO()
        Image.new("RGB", (3, 3), color="white").save(
            output,
            format=image_format,
        )
        content = output.getvalue()
        return SimpleUploadedFile(
            name,
            content,
            content_type="image/png",
        )

    def make_pdf_upload(self, name="resume.pdf"):
        return SimpleUploadedFile(
            name,
            b"%PDF-1.7\nMember page test PDF",
            content_type="application/pdf",
        )

    def upload(self, kind, file_obj):
        return self.client.post(
            self.url,
            {"kind": kind, "file": file_obj},
            format="multipart",
        )

    def test_private_file_previews_return_inline_content(self):
        uploads = (
            ("logo", self.make_image_upload("logo.png"),
             "/api/member-pages/files/preview/logo/", "image/png"),
            ("resume", self.make_pdf_upload(),
             "/api/member-pages/files/preview/resume/", "application/pdf"),
            ("asset", self.make_image_upload("portfolio.png"), None, "image/png"),
        )

        for kind, upload, preview_url, content_type in uploads:
            upload_response = self.upload(kind, upload)
            self.assertEqual(upload_response.status_code, 201)

            if kind == "asset":
                asset_id = upload_response.json()["file"]["id"]
                preview_url = (
                    "/api/member-pages/files/preview/assets/{}/".format(asset_id)
                )

            response = self.client.get(preview_url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], content_type)
            self.assertTrue(response["Content-Disposition"].startswith("inline;"))
            self.assertEqual(response["X-Content-Type-Options"], "nosniff")
            self.assertEqual(response["Cache-Control"], "private, no-store")
            self.assertTrue(b"".join(response.streaming_content))

    def test_cannot_preview_another_membership_asset(self):
        other_user = User.objects.create_user(
            username="other_preview_user",
            email="other_preview@example.com",
            password="Test-password-482!",
        )
        other_org = Organization.objects.create(
            name="Other Preview Studio",
            organization_type="designer",
            status="active",
            owner=other_user,
        )
        other_membership = Membership.objects.create(
            user=other_user,
            organization=other_org,
            role_fk=self.membership.role_fk,
            status="active",
        )
        other_page = MemberPage.objects.create(
            membership=other_membership,
            slug="other-preview-page",
            status="draft",
        )
        other_asset = MemberPageAsset.objects.create(
            page=other_page,
            file=ContentFile(b"private file", name="private.png"),
            original_name="private.png",
            content_type="image/png",
            size_bytes=12,
        )

        response = self.client.get(
            "/api/member-pages/files/preview/assets/{}/".format(other_asset.pk)
        )

        self.assertEqual(response.status_code, 404)

    def test_list_files_for_existing_page(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["asset_count"], 0)
        self.assertEqual(data["max_asset_count"], 10)
        self.assertIsNone(data["logo"])
        self.assertIsNone(data["resume"])
        self.assertEqual(data["assets"], [])

    def test_upload_list_and_delete_asset(self):
        response = self.upload(
            "asset",
            self.make_image_upload("portfolio.png"),
        )

        self.assertEqual(response.status_code, 201)
        asset_id = response.json()["file"]["id"]
        self.assertTrue(
            MemberPageAsset.objects.filter(
                pk=asset_id,
                page=self.page,
            ).exists()
        )

        listing = self.client.get(self.url)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["asset_count"], 1)
        self.assertEqual(
            listing.json()["assets"][0]["name"],
            "portfolio.png",
        )

        asset = MemberPageAsset.objects.get(pk=asset_id)
        stored_name = asset.file.name
        with self.captureOnCommitCallbacks(execute=True):
            delete_response = self.client.delete(
                "{}assets/{}/".format(self.url, asset_id)
            )

        self.assertEqual(delete_response.status_code, 200)
        self.assertFalse(
            MemberPageAsset.objects.filter(pk=asset_id).exists()
        )
        self.assertFalse(asset.file.storage.exists(stored_name))

    def test_upload_and_delete_logo_and_resume(self):
        logo_response = self.upload(
            "logo",
            self.make_image_upload("logo.png"),
        )
        self.assertEqual(logo_response.status_code, 201)

        self.page.refresh_from_db()
        logo_name = self.page.logo.name
        self.assertTrue(self.page.logo.storage.exists(logo_name))

        resume_response = self.upload(
            "resume",
            self.make_pdf_upload(),
        )
        self.assertEqual(resume_response.status_code, 201)

        self.page.refresh_from_db()
        resume_name = self.page.resume.name
        self.assertTrue(self.page.resume.storage.exists(resume_name))

        with self.captureOnCommitCallbacks(execute=True):
            delete_logo = self.client.delete(
                "{}logo/".format(self.url)
            )
            delete_resume = self.client.delete(
                "{}resume/".format(self.url)
            )

        self.assertEqual(delete_logo.status_code, 200)
        self.assertEqual(delete_resume.status_code, 200)

        self.page.refresh_from_db()
        self.assertFalse(self.page.logo)
        self.assertFalse(self.page.resume)
        self.assertFalse(self.page.logo.storage.exists(logo_name))
        self.assertFalse(self.page.resume.storage.exists(resume_name))

    def test_reject_invalid_image_content(self):
        upload = SimpleUploadedFile(
            "fake.png",
            b"this is not an image",
            content_type="image/png",
        )
        response = self.upload("asset", upload)
        self.assertEqual(response.status_code, 400)

    def test_reject_image_extension_that_does_not_match_format(self):
        response = self.upload(
            "asset",
            self.make_image_upload("fake.jpg", "PNG"),
        )
        self.assertEqual(response.status_code, 400)

    def test_reject_pdf_without_pdf_signature(self):
        upload = SimpleUploadedFile(
            "fake.pdf",
            b"this is not a PDF",
            content_type="application/pdf",
        )
        response = self.upload("resume", upload)
        self.assertEqual(response.status_code, 400)

    def test_asset_limit_is_enforced(self):
        for index in range(10):
            MemberPageAsset.objects.create(
                page=self.page,
                file=ContentFile(
                    b"%PDF-test",
                    name="existing-{}.pdf".format(index),
                ),
                original_name="existing-{}.pdf".format(index),
                content_type="application/pdf",
                size_bytes=9,
            )

        response = self.upload(
            "asset",
            self.make_pdf_upload("eleventh.pdf"),
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.page.assets.count(), 10)

    def test_published_page_blocks_upload_and_delete(self):
        upload = self.upload(
            "asset",
            self.make_image_upload("published.png"),
        )
        self.assertEqual(upload.status_code, 201)
        asset_id = upload.json()["file"]["id"]

        self.page.status = "published"
        self.page.save(update_fields=["status"])

        upload_after_publish = self.upload(
            "asset",
            self.make_image_upload("blocked.png"),
        )
        delete_after_publish = self.client.delete(
            "{}assets/{}/".format(self.url, asset_id)
        )

        self.assertEqual(upload_after_publish.status_code, 409)
        self.assertEqual(delete_after_publish.status_code, 409)
        self.assertTrue(
            MemberPageAsset.objects.filter(pk=asset_id).exists()
        )

    def test_cannot_delete_another_membership_asset(self):
        other_user = User.objects.create_user(
            username="other_member_page_user",
            email="other_member_page@example.com",
            password="Test-password-482!",
        )
        other_org = Organization.objects.create(
            name="Other Designer Studio",
            organization_type="designer",
            status="active",
            owner=other_user,
        )
        other_membership = Membership.objects.create(
            user=other_user,
            organization=other_org,
            role_fk=self.membership.role_fk,
            status="active",
        )
        other_page = MemberPage.objects.create(
            membership=other_membership,
            slug="other-member-page-files",
            status="draft",
        )
        other_asset = MemberPageAsset.objects.create(
            page=other_page,
            file=ContentFile(b"%PDF-test", name="private.pdf"),
            original_name="private.pdf",
            content_type="application/pdf",
            size_bytes=9,
        )

        response = self.client.delete(
            "{}assets/{}/".format(self.url, other_asset.pk)
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(
            MemberPageAsset.objects.filter(pk=other_asset.pk).exists()
        )

    def test_customer_membership_cannot_list_or_upload_files(self):
        customer_org = Organization.objects.create(
            name="Customer Files Organization",
            organization_type="customer",
            status="active",
            owner=self.user,
        )
        customer_role = OrganizationRole.objects.create(
            name="owner",
            organization_type="customer",
        )
        customer_membership = Membership.objects.create(
            user=self.user,
            organization=customer_org,
            role_fk=customer_role,
            status="active",
        )

        session = self.client.session
        session[ACTIVE_MEMBERSHIP_SESSION_KEY] = customer_membership.pk
        session.save()

        listing = self.client.get(self.url)
        upload = self.upload(
            "asset",
            self.make_image_upload("forbidden.png"),
        )

        self.assertEqual(listing.status_code, 403)
        self.assertEqual(upload.status_code, 403)

    def test_failed_asset_database_save_removes_uploaded_file(self):
        with patch(
            "member_pages.views.MemberPageAsset.save",
            side_effect=RuntimeError("simulated database save failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.upload("asset", self.make_image_upload("rollback.png"))

        remaining_files = [
            os.path.join(root, filename)
            for root, _directories, filenames in os.walk(
                self.media_directory.name
            )
            for filename in filenames
        ]
        self.assertEqual(remaining_files, [])
        self.assertEqual(self.page.assets.count(), 0)

    def test_storage_delete_failure_does_not_fail_database_delete(self):
        upload_response = self.upload(
            "asset", self.make_image_upload("delete-failure.png")
        )
        self.assertEqual(upload_response.status_code, 201)

        asset_id = upload_response.json()["file"]["id"]
        asset = MemberPageAsset.objects.get(pk=asset_id)
        storage = asset.file.storage
        stored_name = asset.file.name

        with patch.object(
            storage, "delete",
            side_effect=OSError("simulated storage outage"),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.delete(
                    "{}assets/{}/".format(self.url, asset_id)
                )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(MemberPageAsset.objects.filter(pk=asset_id).exists())
        self.assertTrue(storage.exists(stored_name))

    def test_reject_image_decompression_bomb_warning(self):
        with patch("member_pages.views.Image.MAX_IMAGE_PIXELS", 5):
            response = self.upload(
                "asset", self.make_image_upload("large-warning.png")
            )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.page.assets.count(), 0)

    def test_reject_image_decompression_bomb_error(self):
        with patch("member_pages.views.Image.MAX_IMAGE_PIXELS", 4):
            response = self.upload(
                "asset", self.make_image_upload("large-error.png")
            )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.page.assets.count(), 0)
