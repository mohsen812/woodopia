from django.conf import settings
from django.db import models
from django.core.validators import RegexValidator


def member_page_logo_upload_to(instance, filename):
    import os
    import uuid

    extension = os.path.splitext(filename)[1].lower()
    if extension not in (".jpg", ".jpeg", ".png", ".webp"):
        extension = ".jpg"

    return "member_pages/{}/logo/{}{}".format(
        instance.membership_id,
        uuid.uuid4().hex,
        extension,
    )


def member_page_resume_upload_to(instance, filename):
    import os
    import uuid

    extension = os.path.splitext(filename)[1].lower()
    if extension != ".pdf":
        extension = ".pdf"

    return "member_pages/{}/resume/{}{}".format(
        instance.membership_id,
        uuid.uuid4().hex,
        extension,
    )


def member_page_asset_upload_to(instance, filename):
    import os
    import uuid

    extension = os.path.splitext(filename)[1].lower()
    if not extension:
        extension = ".bin"

    return "member_pages/{}/assets/{}{}".format(
        instance.page_id,
        uuid.uuid4().hex,
        extension,
    )


class MemberPage(models.Model):

    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("published", "Published"),
        ("disabled", "Temporarily disabled"),
    ]

    membership = models.OneToOneField(
        "organizations.Membership",
        on_delete=models.PROTECT,
        related_name="member_page",
    )

    slug = models.SlugField(
        max_length=80,
        unique=True,
        validators=[
            RegexValidator(
                regex=r"^[a-zA-Z0-9][a-zA-Z0-9-]*$",
                message="Use English letters, numbers and hyphens.",
            )
        ],
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="draft",
    )

    display_name = models.CharField(max_length=160, blank=True)
    headline = models.CharField(max_length=200, blank=True)
    intro = models.TextField(blank=True)

    logo = models.ImageField(
        upload_to=member_page_logo_upload_to,
        blank=True,
    )

    resume = models.FileField(
        upload_to=member_page_resume_upload_to,
        blank=True,
    )

    html_content = models.TextField(blank=True)
    css_content = models.TextField(blank=True)
    js_content = models.TextField(blank=True)

    html_enabled = models.BooleanField(default=True)
    css_enabled = models.BooleanField(default=True)
    js_enabled = models.BooleanField(default=True)

    use_default_template = models.BooleanField(default=True)
    template_config = models.JSONField(default=dict, blank=True)

    seo_title = models.CharField(max_length=160, blank=True)
    seo_description = models.CharField(max_length=320, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.slug


class MemberPageLink(models.Model):

    LINK_TYPES = [
        ("website", "Website"),
        ("instagram", "Instagram"),
        ("linkedin", "LinkedIn"),
        ("telegram", "Telegram"),
        ("youtube", "YouTube"),
        ("whatsapp", "WhatsApp"),
        ("other", "Other"),
    ]

    page = models.ForeignKey(
        MemberPage,
        on_delete=models.CASCADE,
        related_name="links",
    )

    link_type = models.CharField(
        max_length=20,
        choices=LINK_TYPES,
        default="website",
    )

    title = models.CharField(max_length=100)
    url = models.URLField(max_length=1000)
    icon = models.CharField(max_length=60, blank=True)
    color = models.CharField(max_length=30, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "id"]


class MemberPageAsset(models.Model):

    page = models.ForeignKey(
        MemberPage,
        on_delete=models.CASCADE,
        related_name="assets",
    )

    file = models.FileField(upload_to=member_page_asset_upload_to)
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100, blank=True)
    size_bytes = models.PositiveBigIntegerField(default=0)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]


class MemberPageRevision(models.Model):

    page = models.ForeignKey(
        MemberPage,
        on_delete=models.CASCADE,
        related_name="revisions",
    )

    snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="member_page_revisions",
    )

    class Meta:
        ordering = ["-created_at"]
