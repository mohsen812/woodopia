import re

from django.core.exceptions import ValidationError

from feenet_content.models import ContentPage
from workspace.services import get_active_membership, get_workspace_for_membership

from .models import MemberPage


ALLOWED_MEMBER_PAGE_WORKSPACES = {
    "designer",
    "workshop",
    "consultant",
}

RESERVED_SLUGS = {
    "admin", "accounts", "api", "media", "static",
    "users", "workspace", "projects", "operations",
    "studio", "studio-media", "status",
}


def can_manage_member_page(membership):
    if membership is None or membership.status != "active":
        return False

    workspace = get_workspace_for_membership(membership).get("workspace")
    return workspace in ALLOWED_MEMBER_PAGE_WORKSPACES


def get_manageable_membership(request):
    membership = get_active_membership(request)

    if not can_manage_member_page(membership):
        return None

    return membership


def validate_member_page_slug(slug, current_page=None):
    slug = (slug or "").strip().lower()

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,79}", slug):
        raise ValidationError(
            "آدرس باید با حرف یا عدد انگلیسی شروع شود و فقط شامل حروف انگلیسی، عدد و خط تیره باشد."
        )

    if slug.lower() in RESERVED_SLUGS:
        raise ValidationError("این آدرس رزرو شده است.")

    if ContentPage.objects.filter(slug__iexact=slug).exists():
        raise ValidationError("این آدرس قبلاً برای یکی از صفحات FEENET استفاده شده است.")

    conflicts = MemberPage.objects.filter(slug__iexact=slug)

    if current_page is not None:
        conflicts = conflicts.exclude(pk=current_page.pk)

    if conflicts.exists():
        raise ValidationError("این آدرس قبلاً انتخاب شده است.")

    return slug
