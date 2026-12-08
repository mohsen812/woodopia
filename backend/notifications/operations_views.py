from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from operations.views import _require_operations_access, _operations_navigation_context
from organizations.models import Organization
from projects.models import Project

from .models import Notification, NotificationRecipient
from .services import AUDIENCE_CHOICES, get_recipient_queryset


AUDIENCE_LABELS = {
    "all": "همه کاربران فعال",
    "customer": "کاربران مشتری",
    "workshop": "کاربران کارگاه",
    "designer": "کاربران طراح",
    "consultant": "کاربران مشاور",
    "selected": "کاربران انتخاب‌شده",
}


@login_required
@require_http_methods(["GET", "POST"])
def operations_notifications(request):
    _require_operations_access(request.user)

    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        message = request.POST.get("message", "").strip()
        audience = request.POST.get("audience", "").strip()
        user_ids = request.POST.getlist("user_ids")

        if not title or len(title) > 160:
            messages.error(request, "عنوان الزامی است و نباید بیشتر از ۱۶۰ نویسه باشد.")
            return redirect("operations:notifications")

        if not message:
            messages.error(request, "متن اطلاع‌رسانی الزامی است.")
            return redirect("operations:notifications")

        if audience not in AUDIENCE_CHOICES:
            messages.error(request, "گروه گیرندگان معتبر نیست.")
            return redirect("operations:notifications")

        try:
            recipients = get_recipient_queryset(audience, user_ids)
            recipient_memberships = list(
                recipients.values_list("pk", "user_id")
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("operations:notifications")

        if not recipient_memberships:
            messages.error(request, "هیچ عضویت فعالی برای دریافت این اطلاع‌رسانی پیدا نشد.")
            return redirect("operations:notifications")

        with transaction.atomic():
            notification = Notification.objects.create(
                title=title,
                message=message,
                sender=request.user,
            )
            NotificationRecipient.objects.bulk_create(
                [
                    NotificationRecipient(
                        notification=notification,
                        membership_id=membership_id,
                        user_id=user_id,
                    )
                    for membership_id, user_id in recipient_memberships
                ],
                batch_size=1000,
            )

        messages.success(
            request,
            "اطلاع‌رسانی با موفقیت برای {} عضویت ثبت شد.".format(
                len(recipient_memberships)
            ),
        )
        return redirect("operations:notifications")

    User = get_user_model()
    search_query = request.GET.get("q", "").strip()[:100]
    matching_users = User.objects.none()

    if search_query:
        matching_users = (
            User.objects.filter(
                is_active=True,
                memberships__status="active",
                memberships__organization__status="active",
            )
            .filter(
                Q(email__icontains=search_query)
                | Q(username__icontains=search_query)
                | Q(first_name__icontains=search_query)
                | Q(last_name__icontains=search_query)
            )
            .distinct()
            .order_by("first_name", "last_name", "email")[:50]
        )

    notifications = (
        Notification.objects
        .select_related("sender")
        .annotate(
            recipient_count=Count("recipients", distinct=True),
            read_count=Count(
                "recipients",
                filter=Q(recipients__read_at__isnull=False),
                distinct=True,
            ),
            unread_count=Count(
                "recipients",
                filter=Q(recipients__read_at__isnull=True),
                distinct=True,
            ),
        )
        .order_by("-created_at")[:30]
    )

    report_notification = None
    report_page = None
    report_status = request.GET.get("recipient_status", "all")

    report_id = request.GET.get("report_id", "")
    if report_id.isdigit():
        report_notification = (
            Notification.objects
            .filter(pk=int(report_id))
            .select_related("sender")
            .annotate(
                recipient_count=Count("recipients", distinct=True),
                read_count=Count(
                    "recipients",
                    filter=Q(recipients__read_at__isnull=False),
                    distinct=True,
                ),
                unread_count=Count(
                    "recipients",
                    filter=Q(recipients__read_at__isnull=True),
                    distinct=True,
                ),
            )
            .first()
        )

        if report_notification:
            report_recipients = (
                NotificationRecipient.objects
                .filter(notification=report_notification)
                .select_related("user")
                .order_by("read_at", "user__email")
            )

            if report_status == "read":
                report_recipients = report_recipients.filter(
                    read_at__isnull=False
                )
            elif report_status == "unread":
                report_recipients = report_recipients.filter(
                    read_at__isnull=True
                )
            else:
                report_status = "all"

            report_page = Paginator(report_recipients, 50).get_page(
                request.GET.get("page")
            )

    navigation = _operations_navigation_context()

    avatar = getattr(request.user, "avatar", None)
    try:
        avatar_url = avatar.url if avatar and avatar.name else ""
    except (ValueError, OSError):
        avatar_url = ""

    context = {
        "operations_section": "notifications",
        "audience_labels": AUDIENCE_LABELS,
        "search_query": search_query,
        "matching_users": matching_users,
        "notifications": notifications,
        "report_notification": report_notification,
        "report_page": report_page,
        "report_status": report_status,
        "now": timezone.localtime(),
        "active_workspace_avatar_url": avatar_url,
        "active_workspace_avatar_label": "تصویر پروفایل",
        "active_workspace_avatar_can_manage": False,
        "active_workspace_label": "مرکز عملیات",
        "workspace_account_url": reverse("operations:account"),
        "pending_access_count": navigation["nav_pending_access_count"],
        "pending_application_count": navigation["nav_pending_application_count"],
        "consultant_assignment_projects": Project.objects.filter(
            status__in=["consulting", "tender", "production"]
        ),
        "workshops": Organization.objects.filter(
            organization_type="workshop"
        ),
    }

    return render(request, "operations/dashboard.html", context)
