from django.test import TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
import tempfile
from io import BytesIO
import os
from django.urls import reverse
from django.test import override_settings
from django.core.cache import cache
from django.core import mail
from urllib.parse import urlsplit

from organizations.models import Membership, Organization
from .models import User


class CustomerRegistrationTests(TestCase):
    def registration_data(self, **overrides):
        data = {
            "first_name": "کاربر",
            "last_name": "آزمایشی",
            "email": "customer@example.com",
            "password1": "S3cure-Long-Password-482!",
        }
        data.update(overrides)
        return data

    def test_customer_can_register_and_is_logged_in(self):
        response = self.client.post(
            reverse("register"),
            self.registration_data(),
        )

        self.assertRedirects(response, "/workspace/")
        user = User.objects.get(email="customer@example.com")
        self.assertEqual(user.first_name, "کاربر")
        self.assertEqual(user.last_name, "آزمایشی")
        self.assertTrue(user.check_password("S3cure-Long-Password-482!"))
        self.assertFalse(user.is_email_verified)
        self.assertTrue(self.client.session.get("_auth_user_id"))

        organization = Organization.objects.get(owner=user)
        self.assertEqual(organization.organization_type, "customer")
        self.assertEqual(organization.legal_type, "individual")
        self.assertTrue(organization.account_code)
        self.assertEqual(organization.name, organization.account_code)
        self.assertRegex(
            organization.account_code,
            r"^[A-Za-z]+-[0-9A-F]{4}$",
        )

        membership = Membership.objects.get(
            user=user,
            organization=organization,
        )
        self.assertEqual(membership.role, "owner")
        self.assertEqual(membership.status, "active")

    def test_duplicate_email_is_rejected(self):
        User.objects.create_user(
            username="existing",
            email="existing@example.com",
            password="Existing-password-482!",
        )

        response = self.client.post(
            reverse("register"),
            self.registration_data(
                email="EXISTING@example.com",
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            User.objects.filter(email__iexact="existing@example.com").count(),
            1,
        )

    def test_registration_form_has_exactly_four_fields(self):
        from users.forms import CustomerRegistrationForm

        self.assertEqual(
            list(CustomerRegistrationForm.base_fields),
            ["first_name", "last_name", "email", "password1"],
        )

    def test_weak_password_is_rejected(self):
        response = self.client.post(
            reverse("register"),
            self.registration_data(
                email="weak-password@example.com",
                password1="123",
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            User.objects.filter(email="weak-password@example.com").exists()
        )

    def test_authenticated_user_cannot_create_another_signup(self):
        user = User.objects.create_user(
            username="already",
            email="already@example.com",
            password="Existing-password-482!",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("register"))

        self.assertRedirects(response, "/")

class CustomerAccountTests(TestCase):
    def setUp(self):
        self.media_temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.media_temp.cleanup)
        self.media_settings = override_settings(MEDIA_ROOT=self.media_temp.name)
        self.media_settings.enable()
        self.addCleanup(self.media_settings.disable)

        self.user = User.objects.create_user(
            username="account-customer",
            email="account@example.com",
            password="Current-Secure-Password-482!",
            first_name="نام",
            last_name="آزمایشی",
            phone="09120000000",
            is_email_verified=True,
        )

        organization = Organization.objects.create(
            name="Test Customer",
            organization_type="customer",
            legal_type="individual",
            status="active",
            owner=self.user,
        )

        Membership.objects.create(
            user=self.user,
            organization=organization,
            role="owner",
            status="active",
        )

        self.client.force_login(self.user)

    def make_avatar(self, color=(20, 120, 180)):
        buffer = BytesIO()
        Image.new("RGB", (20, 20), color=color).save(buffer, format="PNG")
        return SimpleUploadedFile(
            "avatar.png",
            buffer.getvalue(),
            content_type="image/png",
        )

    def test_avatar_can_be_uploaded(self):
        response = self.client.post(
            reverse("customer_avatar_update"),
            {
                "next": "/users/account/",
                "avatar": self.make_avatar(),
            },
        )

        self.assertRedirects(response, "/users/account/")
        self.user.refresh_from_db()
        self.assertTrue(self.user.avatar)
        self.assertTrue(self.user.avatar.storage.exists(self.user.avatar.name))
        self.assertTrue(self.user.avatar.name.startswith("profile/avatars/"))

    def test_avatar_rejects_invalid_file(self):
        invalid_file = SimpleUploadedFile(
            "not-an-image.txt",
            b"This is not an image.",
            content_type="text/plain",
        )
        response = self.client.post(
            reverse("customer_avatar_update"),
            {
                "next": "/users/account/",
                "avatar": invalid_file,
            },
            follow=True,
        )

        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)
        self.assertContains(response, "تصویر معتبر نیست")

    def test_replacing_avatar_deletes_old_file(self):
        self.client.post(
            reverse("customer_avatar_update"),
            {"next": "/users/account/", "avatar": self.make_avatar()},
        )
        self.user.refresh_from_db()
        old_name = self.user.avatar.name
        storage = self.user.avatar.storage
        self.assertTrue(storage.exists(old_name))

        self.client.post(
            reverse("customer_avatar_update"),
            {
                "next": "/users/account/",
                "avatar": self.make_avatar(color=(180, 80, 40)),
            },
        )

        self.user.refresh_from_db()
        self.assertTrue(self.user.avatar)
        self.assertNotEqual(self.user.avatar.name, old_name)
        self.assertFalse(storage.exists(old_name))
        self.assertTrue(storage.exists(self.user.avatar.name))

    def test_avatar_can_be_deleted(self):
        self.client.post(
            reverse("customer_avatar_update"),
            {"next": "/users/account/", "avatar": self.make_avatar()},
        )
        self.user.refresh_from_db()
        old_name = self.user.avatar.name
        storage = self.user.avatar.storage

        response = self.client.post(
            reverse("customer_avatar_update"),
            {
                "action": "delete",
                "next": "/users/account/",
            },
        )

        self.assertRedirects(response, "/users/account/")
        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)
        self.assertFalse(storage.exists(old_name))

    def test_avatar_rejects_files_larger_than_five_megabytes(self):
        image = Image.frombytes(
            "RGB",
            (1500, 1500),
            os.urandom(1500 * 1500 * 3),
        )
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        image_data = buffer.getvalue()

        self.assertGreater(len(image_data), 5 * 1024 * 1024)

        large_file = SimpleUploadedFile(
            "large-avatar.png",
            image_data,
            content_type="image/png",
        )
        response = self.client.post(
            reverse("customer_avatar_update"),
            {
                "next": "/users/account/",
                "avatar": large_file,
            },
            follow=True,
        )

        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)
        self.assertContains(
            response,
            "حجم تصویر نباید بیشتر از ۵ مگابایت باشد.",
        )

    def test_profile_can_be_updated(self):
        response = self.client.post(
            "/users/profile/",
            {
                "first_name": "نام جدید",
                "last_name": "نام خانوادگی جدید",
                "email": "new-account@example.com",
                "phone": "09121111111",
            },
        )

        self.assertRedirects(response, "/users/account/")
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "نام جدید")
        self.assertEqual(self.user.last_name, "نام خانوادگی جدید")
        self.assertEqual(self.user.email, "new-account@example.com")
        self.assertEqual(self.user.phone, "09121111111")
        self.assertFalse(self.user.is_email_verified)

    def test_profile_rejects_duplicate_email(self):
        User.objects.create_user(
            username="another-customer",
            email="other@example.com",
            password="Other-Secure-Password-482!",
        )

        response = self.client.post(
            "/users/profile/",
            {
                "first_name": "نام",
                "last_name": "آزمایشی",
                "email": "OTHER@example.com",
                "phone": "09120000000",
            },
            follow=True,
        )

        self.assertRedirects(response, "/users/account/")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "account@example.com")
        self.assertContains(response, "این ایمیل قبلاً برای حساب دیگری ثبت شده است.")

    def test_profile_keeps_email_verification_if_email_is_unchanged(self):
        response = self.client.post(
            "/users/profile/",
            {
                "first_name": self.user.first_name,
                "last_name": self.user.last_name,
                "email": "ACCOUNT@example.com",
                "phone": self.user.phone,
            },
        )

        self.assertRedirects(response, "/users/account/")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "account@example.com")
        self.assertTrue(self.user.is_email_verified)

    def test_password_can_be_changed_and_session_is_preserved(self):
        response = self.client.post(
            "/users/password-change/",
            {
                "old_password": "Current-Secure-Password-482!",
                "new_password1": "New-Secure-Password-937!x",
                "new_password2": "New-Secure-Password-937!x",
            },
        )

        self.assertRedirects(response, "/users/account/")
        self.user.refresh_from_db()
        self.assertTrue(
            self.user.check_password("New-Secure-Password-937!x")
        )
        self.assertTrue(self.client.session.get("_auth_user_id"))

        session_response = self.client.get("/users/profile/")
        self.assertEqual(session_response.status_code, 405)

    def test_password_change_rejects_wrong_current_password(self):
        response = self.client.post(
            "/users/password-change/",
            {
                "old_password": "Wrong-Current-Password-482!",
                "new_password1": "New-Secure-Password-937!x",
                "new_password2": "New-Secure-Password-937!x",
            },
            follow=True,
        )

        self.assertRedirects(response, "/users/account/")
        self.user.refresh_from_db()
        self.assertTrue(
            self.user.check_password("Current-Secure-Password-482!")
        )
        self.assertContains(response, "رمز عبور فعلی")

    def test_account_endpoints_require_login(self):
        self.client.logout()

        profile_response = self.client.post(
            "/users/profile/",
            {
                "first_name": "تغییر",
                "last_name": "غیرمجاز",
                "email": "account@example.com",
                "phone": "",
            },
        )
        password_response = self.client.post(
            "/users/password-change/",
            {
                "old_password": "Current-Secure-Password-482!",
                "new_password1": "New-Secure-Password-937!x",
                "new_password2": "New-Secure-Password-937!x",
            },
        )

        self.assertEqual(profile_response.status_code, 302)
        self.assertEqual(password_response.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "نام")


@override_settings(
    AUTHENTICATION_BACKENDS=["users.backends.EmailOrUsernameBackend"]
)
class EmailOrUsernameLoginTests(TestCase):
    password = "S3cure-Login-Password-482!"

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="login-user",
            email="login@example.com",
            password=self.password,
        )

    def test_login_with_email(self):
        response = self.client.post(
            reverse("login"),
            {
                "username": "login@example.com",
                "password": self.password,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            str(self.client.session["_auth_user_id"]),
            str(self.user.pk),
        )

    def test_login_with_username(self):
        response = self.client.post(
            reverse("login"),
            {
                "username": "login-user",
                "password": self.password,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            str(self.client.session["_auth_user_id"]),
            str(self.user.pk),
        )

    def test_remember_me_sets_thirty_day_session(self):
        response = self.client.post(
            reverse("login"),
            {
                "username": "login@example.com",
                "password": self.password,
                "remember_me": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.client.session.get_expiry_age(),
            60 * 60 * 24 * 30,
        )

    def test_unchecked_remember_me_uses_browser_session(self):
        response = self.client.post(
            reverse("login"),
            {
                "username": "login@example.com",
                "password": self.password,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            self.client.session.get_expire_at_browser_close()
        )


@override_settings(
    AUTHENTICATION_BACKENDS=["users.backends.EmailOrUsernameBackend"],
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class PasswordResetFlowTests(TestCase):
    password = "S3cure-Login-Password-482!"

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="reset-user",
            email="reset@example.com",
            password=self.password,
        )

    def test_forgot_password_link_only_appears_after_failed_login(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "رمز عبور را فراموش کرده‌اید؟")

        response = self.client.post(
            reverse("login"),
            {
                "username": "reset-user",
                "password": "Definitely-Wrong-Password!",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "رمز عبور را فراموش کرده‌اید؟")
        self.assertContains(response, reverse("password_reset"))

    def test_password_reset_email_and_password_change(self):
        response = self.client.post(
            reverse("password_reset"),
            {"email": self.user.email},
        )
        self.assertRedirects(response, reverse("password_reset_done"))

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("FEE", mail.outbox[0].subject)

        reset_url = next(
            line.strip()
            for line in mail.outbox[0].body.splitlines()
            if "/accounts/reset/" in line
        )
        reset_path = urlsplit(reset_url).path

        response = self.client.get(reset_path, follow=True)
        self.assertEqual(response.status_code, 200)
        confirm_path = response.request["PATH_INFO"]

        new_password = "New-Secure-Password-753!"
        response = self.client.post(
            confirm_path,
            {
                "new_password1": new_password,
                "new_password2": new_password,
            },
        )
        self.assertRedirects(
            response,
            reverse("password_reset_complete"),
        )

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))

    def test_unknown_email_has_same_generic_completion_response(self):
        response = self.client.post(
            reverse("password_reset"),
            {"email": "not-registered@example.com"},
        )
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)
