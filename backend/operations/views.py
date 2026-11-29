from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from datetime import timedelta

from django.db.models import Count, Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from access.models import AccessRequest
from access.services import approve_access_request
from organizations.models import Membership, Organization, OrganizationApplication
from operations.models import (
    OnlineUserSnapshot,
    UserPresence,
    WorkshopStatusLog,
    TenderAvailabilityLog,
)
from organizations.models import OrganizationReviewLog
from projects.models import (
    Project,
    ProjectAssignment,
    ProjectActivity,
    ProjectDesignerParticipation,
)
from projects.services import (
    reassign_project_consultant,
    reassign_project_designer,
)
from django.contrib.auth import get_user_model


OPERATIONS_GROUP_NAME = "FEEMAAS Operations"


def _require_operations_access(user):
    if not user.groups.filter(name=OPERATIONS_GROUP_NAME).exists():
        raise PermissionDenied


@login_required
@require_POST
def reassign_consultant(request, project_id):
    _require_operations_access(request.user)

    membership_id = request.POST.get("membership_id", "").strip()
    if not membership_id.isdigit():
        messages.error(request, "شناسه عضویت مشاور معتبر نیست.")
        return redirect("operations:dashboard")

    project = get_object_or_404(Project, pk=project_id)
    membership = get_object_or_404(Membership, pk=int(membership_id))

    try:
        assignment, changed = reassign_project_consultant(
            project=project,
            membership=membership,
            operations_user=request.user,
        )
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("operations:dashboard")

    if changed:
        from chat.services import refresh_project_chat_access

        transaction.on_commit(
            lambda: refresh_project_chat_access(
                project.pk,
                added_by=request.user,
            )
        )
        messages.success(request, "مشاور پروژه با موفقیت تغییر کرد.")
    else:
        messages.info(request, "این مشاور از قبل مسئول فعال پروژه است.")

    return redirect("operations:dashboard")


@login_required
@require_POST
def reassign_designer(request, project_id):
    _require_operations_access(request.user)

    membership_id = request.POST.get("membership_id", "").strip()
    if not membership_id.isdigit():
        messages.error(request, "شناسه عضویت طراح معتبر نیست.")
        return redirect("operations:dashboard")

    project = get_object_or_404(Project, pk=project_id)
    membership = get_object_or_404(Membership, pk=int(membership_id))

    try:
        participation, changed = reassign_project_designer(
            project=project,
            membership=membership,
            operations_user=request.user,
        )
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("operations:dashboard")

    if changed:
        from chat.services import refresh_project_chat_access

        transaction.on_commit(
            lambda: refresh_project_chat_access(
                project.pk,
                added_by=request.user,
            )
        )
        messages.success(request, "طراح مسئول پروژه با موفقیت تغییر کرد.")
    else:
        messages.info(request, "این طراح از قبل طراح مسئول فعال پروژه است.")

    return redirect("operations:dashboard")


@login_required
def operations_dashboard(request):
    _require_operations_access(request.user)

    if request.method == "POST":
        return redirect("operations:dashboard")

    User = get_user_model()

    consultant_assignment_projects = (
        Project.objects
        .filter(status__in=["consulting", "tender", "production"])
        .select_related("customer")
        .prefetch_related(
            Prefetch(
                "assignments",
                queryset=ProjectAssignment.objects.filter(
                    status="active"
                ).select_related(
                    "membership__user",
                    "membership__organization",
                ),
                to_attr="active_consultant_assignments",
            )
        )
        .order_by("-updated_at")
    )

    available_consultant_memberships = (
        Membership.objects
        .filter(
            status="active",
            role_fk__name="consultant",
            organization__status="active",
            user__is_active=True,
        )
        .select_related("user", "organization", "role_fk")
        .order_by("organization__name", "user__username")
    )


    designer_assignment_projects = (
        Project.objects
        .filter(status__in=["draft", "consulting", "tender", "production"])
        .select_related("customer")
        .prefetch_related(
            Prefetch(
                "designer_participations",
                queryset=ProjectDesignerParticipation.objects.filter(
                    status="active",
                    participation_role="lead",
                ).select_related(
                    "membership__user",
                    "membership__organization",
                ),
                to_attr="active_designer_participations",
            )
        )
        .order_by("-updated_at")
    )

    available_designer_memberships = (
        Membership.objects
        .filter(
            status="active",
            role_fk__name="designer",
            organization__organization_type="designer",
            organization__status="active",
            user__is_active=True,
        )
        .select_related("user", "organization", "role_fk")
        .order_by("organization__name", "user__username")
    )

    projects_by_status = list(
        Project.objects.values("status")
        .annotate(total=Count("id"))
        .order_by("status")
    )

    project_total = Project.objects.count()
    completed_projects = Project.objects.filter(status="completed").count()
    closed_projects = Project.objects.filter(
        status__in=["completed", "cancelled"]
    ).count()

    access_total = AccessRequest.objects.count()
    access_reviewed = AccessRequest.objects.filter(
        status__in=["approved", "rejected"]
    ).count()

    for item in projects_by_status:
        item["label"] = dict(Project.STATUS_CHOICES).get(
            item["status"], item["status"]
        )
        item["percentage"] = round(
            item["total"] * 100 / project_total
        ) if project_total else 0

    organization_user_counts = {}
    for organization_type, _label in Organization.ORGANIZATION_TYPES:
        organization_user_counts[organization_type] = User.objects.filter(
            is_active=True
        ).filter(
            Q(
                owned_organizations__organization_type=organization_type,
                owned_organizations__status="active",
            )
            | Q(
                memberships__organization__organization_type=organization_type,
                memberships__organization__status="active",
                memberships__status="active",
            )
        ).distinct().count()

    operations_user_count = User.objects.filter(
        is_active=True,
        groups__name=OPERATIONS_GROUP_NAME,
    ).distinct().count()

    context = {
        "organization_user_counts": organization_user_counts,
        "operations_user_count": operations_user_count,
        "total_users": User.objects.count(),
        "active_users": User.objects.filter(is_active=True).count(),
        "total_organizations": Organization.objects.count(),
        "active_organizations": Organization.objects.filter(
            status="active"
        ).count(),
        "pending_organizations": Organization.objects.filter(
            status="pending"
        ).count(),
        "total_projects": project_total,
        "completed_projects": completed_projects,
        "open_projects": Project.objects.exclude(
            status__in=["completed", "cancelled"]
        ).count(),
        "projects_by_status": projects_by_status,
        "project_status_labels": dict(Project.STATUS_CHOICES),
        "consultant_assignment_projects": consultant_assignment_projects,
        "available_consultant_memberships": available_consultant_memberships,
        "designer_assignment_projects": designer_assignment_projects,
        "available_designer_memberships": available_designer_memberships,
        "pending_access_requests": AccessRequest.objects.filter(
            status="pending"
        ).select_related("user").order_by("-created_at")[:12],
        "pending_access_count": AccessRequest.objects.filter(
            status="pending"
        ).count(),
        "recent_access_requests": AccessRequest.objects.select_related(
            "user", "reviewed_by"
        ).order_by("-created_at")[:8],
        "pending_applications": OrganizationApplication.objects.filter(
            status__in=["pending", "edit_required"]
        ).select_related("applicant").order_by("-created_at")[:8],
        "pending_application_count": OrganizationApplication.objects.filter(
            status__in=["pending", "edit_required"]
        ).count(),
        "workshops": Organization.objects.filter(
            organization_type="workshop",
        ).select_related("owner").order_by("name"),
        "recent_workshop_status_logs": WorkshopStatusLog.objects.filter(
            organization__organization_type="workshop",
        ).select_related(
            "organization", "changed_by"
        )[:10],
        "recent_tender_availability_logs": TenderAvailabilityLog.objects.filter(
            organization__organization_type="workshop",
        ).select_related(
            "organization", "changed_by"
        )[:10],
        "total_access_requests": access_total,
        "reviewed_access_requests": access_reviewed,
        "review_rate": round(access_reviewed * 100 / access_total)
        if access_total else 0,
        "completion_rate": round(completed_projects * 100 / project_total)
        if project_total else 0,
        "project_close_rate": round(closed_projects * 100 / project_total)
        if project_total else 0,
        "now": timezone.localtime(),
    }

    context["project_close_angle"] = (
        context["project_close_rate"] * 1.8 - 90
    )
    context["review_angle"] = context["review_rate"] * 1.8 - 90

    avatar = getattr(request.user, "avatar", None)
    try:
        avatar_url = avatar.url if avatar and avatar.name else ""
    except (ValueError, OSError):
        avatar_url = ""

    context.update({
        "active_workspace_avatar_url": avatar_url,
        "active_workspace_avatar_label": "\u062a\u0635\u0648\u06cc\u0631 \u067e\u0631\u0648\u0641\u0627\u06cc\u0644",
        "active_workspace_avatar_can_manage": False,
        "active_workspace_label": "\u0645\u0631\u06a9\u0632 \u0639\u0645\u0644\u06cc\u0627\u062a",
        "workspace_account_url": reverse("operations:account"),
    })

    return render(request, "operations/dashboard.html", context)


def _operations_navigation_context():
    """Accurate sidebar counters shared by Operations Center pages."""
    return {
        "nav_pending_access_count": AccessRequest.objects.filter(
            status="pending"
        ).count(),
        "nav_pending_application_count": OrganizationApplication.objects.filter(
            status__in=["pending", "edit_required"]
        ).count(),
        "nav_unassigned_project_count": Project.objects.filter(
            status__in=["consulting", "tender", "production"]
        ).exclude(
            assignments__status="active"
        ).distinct().count(),
        "nav_workshop_count": Organization.objects.filter(
            organization_type="workshop"
        ).count(),
    }


def _operations_page_context(request, extra=None):
    context = _operations_navigation_context()
    context["operations_section"] = ""
    if extra:
        context.update(extra)
    return context


@login_required
@require_GET
def operations_access_requests(request):
    _require_operations_access(request.user)

    queryset = AccessRequest.objects.select_related(
        "user", "reviewed_by", "created_organization", "created_membership"
    ).order_by("-created_at")

    status = request.GET.get("status", "").strip()
    request_type = request.GET.get("type", "").strip()
    search = request.GET.get("q", "").strip()

    if status in {"pending", "approved", "rejected"}:
        queryset = queryset.filter(status=status)
    else:
        status = ""

    if request_type in {"workshop", "consultant", "designer"}:
        queryset = queryset.filter(requested_type=request_type)
    else:
        request_type = ""

    if search:
        queryset = queryset.filter(
            Q(user__email__icontains=search)
            | Q(user__first_name__icontains=search)
            | Q(user__last_name__icontains=search)
            | Q(organization_name__icontains=search)
        )

    page_obj = Paginator(queryset, 20).get_page(request.GET.get("page"))
    context = _operations_page_context(request, {
        "operations_section": "access_requests",
        "page_obj": page_obj,
        "items": page_obj.object_list,
        "filter_status": status,
        "filter_type": request_type,
        "search_query": search,
        "total_count": queryset.count(),
    })
    return render(request, "operations/access_requests.html", context)


@login_required
@require_GET
def operations_organization_requests(request):
    _require_operations_access(request.user)

    queryset = OrganizationApplication.objects.select_related(
        "applicant", "reviewed_by"
    ).prefetch_related(
        "review_logs", "review_logs__reviewer"
    ).order_by("-created_at")

    status = request.GET.get("status", "").strip()
    request_type = request.GET.get("type", "").strip()
    search = request.GET.get("q", "").strip()

    if status in {"pending", "edit_required", "approved", "rejected"}:
        queryset = queryset.filter(status=status)
    else:
        status = ""

    if request_type in {"customer", "workshop", "designer", "company"}:
        queryset = queryset.filter(requested_type=request_type)
    else:
        request_type = ""

    if search:
        queryset = queryset.filter(
            Q(applicant__email__icontains=search)
            | Q(applicant__first_name__icontains=search)
            | Q(applicant__last_name__icontains=search)
            | Q(organization_name__icontains=search)
        )

    page_obj = Paginator(queryset, 20).get_page(request.GET.get("page"))
    context = _operations_page_context(request, {
        "operations_section": "organization_requests",
        "page_obj": page_obj,
        "items": page_obj.object_list,
        "filter_status": status,
        "filter_type": request_type,
        "search_query": search,
        "total_count": queryset.count(),
    })
    return render(request, "operations/organization_requests.html", context)


@login_required
@require_GET
def operations_projects(request):
    _require_operations_access(request.user)

    queryset = Project.objects.select_related(
        "customer", "created_by"
    ).prefetch_related(
        Prefetch(
            "assignments",
            queryset=ProjectAssignment.objects.filter(
                status="active"
            ).select_related(
                "membership__user", "membership__organization", "assigned_by"
            ),
            to_attr="active_consultant_assignments",
        )
    ).order_by("-updated_at")

    status = request.GET.get("status", "").strip()
    search = request.GET.get("q", "").strip()

    valid_statuses = {value for value, _label in Project.STATUS_CHOICES}
    if status in valid_statuses:
        queryset = queryset.filter(status=status)
    else:
        status = ""

    if search:
        queryset = queryset.filter(
            Q(title__icontains=search)
            | Q(customer__name__icontains=search)
        )

    page_obj = Paginator(queryset, 20).get_page(request.GET.get("page"))
    available_consultant_memberships = Membership.objects.filter(
        status="active",
        role_fk__name="consultant",
        organization__status="active",
        user__is_active=True,
    ).select_related(
        "user", "organization", "role_fk"
    ).order_by("organization__name", "user__username")

    context = _operations_page_context(request, {
        "operations_section": "projects",
        "page_obj": page_obj,
        "items": page_obj.object_list,
        "filter_status": status,
        "search_query": search,
        "total_count": queryset.count(),
        "project_status_labels": dict(Project.STATUS_CHOICES),
        "available_consultant_memberships": available_consultant_memberships,
    })
    return render(request, "operations/projects.html", context)


@login_required
@require_GET
def operations_workshops(request):
    _require_operations_access(request.user)

    queryset = Organization.objects.filter(
        organization_type="workshop"
    ).select_related("owner").order_by("name")

    status = request.GET.get("status", "").strip()
    search = request.GET.get("q", "").strip()

    if status in {"pending", "active", "suspended", "rejected"}:
        queryset = queryset.filter(status=status)
    else:
        status = ""

    if search:
        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(account_code__icontains=search)
            | Q(owner__email__icontains=search)
        )

    page_obj = Paginator(queryset, 20).get_page(request.GET.get("page"))
    context = _operations_page_context(request, {
        "operations_section": "workshops",
        "page_obj": page_obj,
        "items": page_obj.object_list,
        "filter_status": status,
        "search_query": search,
        "total_count": queryset.count(),
    })
    return render(request, "operations/workshops.html", context)


@login_required
@require_GET
def operations_activity(request):
    _require_operations_access(request.user)

    kind = request.GET.get("kind", "").strip()
    events = []

    if kind in {"", "project"}:
        for item in ProjectActivity.objects.select_related(
            "project", "actor"
        ).order_by("-created_at")[:60]:
            events.append({
                "kind": "project",
                "created_at": item.created_at,
                "actor": item.actor,
                "title": item.get_event_type_display(),
                "description": item.project.title,
                "object": item.project,
            })

    if kind in {"", "workshop"}:
        for item in WorkshopStatusLog.objects.filter(
            organization__organization_type="workshop"
        ).select_related(
            "organization", "changed_by"
        ).order_by("-created_at")[:60]:
            events.append({
                "kind": "workshop",
                "created_at": item.created_at,
                "actor": item.changed_by,
                "title": "تغییر وضعیت کارگاه",
                "description": item.organization.name,
                "detail": item.reason,
                "object": item.organization,
            })

    if kind in {"", "tender"}:
        for item in TenderAvailabilityLog.objects.filter(
            organization__organization_type="workshop"
        ).select_related(
            "organization", "changed_by"
        ).order_by("-created_at")[:60]:
            events.append({
                "kind": "tender",
                "created_at": item.created_at,
                "actor": item.changed_by,
                "title": "تغییر دسترس‌پذیری مناقصه",
                "description": item.organization.name,
                "object": item.organization,
            })

    if kind in {"", "organization"}:
        for item in OrganizationReviewLog.objects.select_related(
            "application", "application__applicant", "reviewer"
        ).order_by("-created_at")[:60]:
            events.append({
                "kind": "organization",
                "created_at": item.created_at,
                "actor": item.reviewer,
                "title": item.get_action_display(),
                "description": item.application.organization_name,
                "detail": item.comment,
                "object": item.application,
            })

    events.sort(key=lambda event: event["created_at"], reverse=True)
    page_obj = Paginator(events, 30).get_page(request.GET.get("page"))

    context = _operations_page_context(request, {
        "operations_section": "activity",
        "page_obj": page_obj,
        "items": page_obj.object_list,
        "filter_kind": kind,
        "total_count": len(events),
    })
    return render(request, "operations/activity.html", context)


@login_required
@require_GET
def api_online_users(request):
    _require_operations_access(request.user)

    now = timezone.now()
    minute_bucket = now.replace(second=0, microsecond=0)
    online_cutoff = now - timedelta(minutes=5)

    online_count = UserPresence.objects.filter(
        last_seen__gte=online_cutoff,
        user__is_active=True,
    ).count()

    OnlineUserSnapshot.objects.update_or_create(
        recorded_at=minute_bucket,
        defaults={"online_count": online_count},
    )

    snapshots = OnlineUserSnapshot.objects.filter(
        recorded_at__gte=minute_bucket - timedelta(minutes=59),
        recorded_at__lte=minute_bucket,
    ).order_by("recorded_at")

    return JsonResponse({
        "online_count": online_count,
        "window_minutes": 5,
        "recorded_at": now.isoformat(),
        "points": [
            {
                "time": item.recorded_at.isoformat(),
                "count": item.online_count,
            }
            for item in snapshots
        ],
    })


@login_required
@require_POST
def review_access_request(request, request_id):
    _require_operations_access(request.user)

    action = request.POST.get("action", "").strip()
    return_to_detail = request.POST.get("return_to") == "detail"

    with transaction.atomic():
        access_request = get_object_or_404(
            AccessRequest.objects.select_for_update(),
            pk=request_id,
        )

        if access_request.status != "pending":
            messages.warning(
                request,
                "این درخواست قبلاً بررسی شده است؛ وضعیت آن تغییر نکرد.",
            )
            if return_to_detail:
                return redirect(
                    "operations:access_request_detail",
                    request_id=request_id,
                )
            return redirect("operations:dashboard")

        if action == "approve":
            approve_access_request(access_request.pk, request.user)
            messages.success(
                request,
                "درخواست تأیید شد و سازمان و عضویت مربوطه ایجاد شدند.",
            )

        elif action == "reject":
            access_request.status = "rejected"
            access_request.reviewed_by = request.user
            access_request.reviewed_at = timezone.now()
            access_request.save(
                update_fields=["status", "reviewed_by", "reviewed_at"]
            )
            messages.success(request, "درخواست با موفقیت رد شد.")

        else:
            messages.error(request, "عملیات درخواستی معتبر نیست.")

    if return_to_detail:
        return redirect(
            "operations:access_request_detail",
            request_id=request_id,
        )
    return redirect("operations:dashboard")



@login_required
@require_POST
def change_workshop_status(request, organization_id):
    _require_operations_access(request.user)

    requested_status = request.POST.get("status", "").strip()
    reason = request.POST.get("reason", "").strip()

    if not reason:
        messages.error(request, "ثبت علت تغییر وضعیت الزامی است.")
        return redirect("operations:dashboard")

    if len(reason) > 500:
        messages.error(request, "علت تغییر وضعیت نمی‌تواند بیشتر از ۵۰۰ کاراکتر باشد.")
        return redirect("operations:dashboard")

    if requested_status not in ("active", "suspended"):
        messages.error(request, "وضعیت درخواستی معتبر نیست.")
        return redirect("operations:dashboard")

    with transaction.atomic():
        workshop = get_object_or_404(
            Organization.objects.select_for_update(),
            pk=organization_id,
            organization_type="workshop",
        )

        previous_status = workshop.status

        if previous_status not in ("active", "suspended"):
            messages.error(
                request,
                "فقط کارگاه‌های فعال یا تعلیق‌شده را می‌توان تغییر وضعیت داد.",
            )
            return redirect("operations:dashboard")

        if previous_status == requested_status:
            messages.info(request, "وضعیت کارگاه از قبل همین مقدار است.")
            return redirect("operations:dashboard")

        workshop.status = requested_status
        workshop.save(update_fields=["status", "updated_at"])

        WorkshopStatusLog.objects.create(
            organization=workshop,
            previous_status=previous_status,
            new_status=requested_status,
            changed_by=request.user,
            reason=reason,
        )

    if requested_status == "suspended":
        messages.success(request, "کارگاه با موفقیت تعلیق شد.")
    else:
        messages.success(request, "کارگاه با موفقیت فعال شد.")

    return redirect("operations:dashboard")


@login_required
def operations_account(request):
    _require_operations_access(request.user)

    form = PasswordChangeForm(request.user)

    if request.method == "POST":
        action = request.POST.get("action", "").strip()

        if action == "logout":
            logout(request)
            return redirect("/")

        if action == "change_password":
            form = PasswordChangeForm(request.user, request.POST)
            if form.is_valid():
                user = form.save()
                update_session_auth_hash(request, user)
                messages.success(request, "رمز عبور با موفقیت تغییر کرد.")
                return redirect("operations:account")
            messages.error(request, "لطفاً خطاهای فرم تغییر رمز را بررسی کنید.")
        else:
            messages.error(request, "عملیات درخواستی معتبر نیست.")

    return render(
        request,
        "operations/account.html",
        {"form": form},
    )

@login_required
@require_POST
def change_workshop_tender_availability(request, organization_id):
    _require_operations_access(request.user)

    requested_value = request.POST.get("is_tender_available", "").strip().lower()

    if requested_value not in ("true", "false"):
        messages.error(request, "وضعیت دسترس‌پذیری ارسالی معتبر نیست.")
        return redirect("operations:dashboard")

    available = requested_value == "true"

    with transaction.atomic():
        workshop = get_object_or_404(
            Organization.objects.select_for_update(),
            pk=organization_id,
            organization_type="workshop",
        )

        previous_value = workshop.is_tender_available

        if previous_value == available:
            messages.info(request, "وضعیت دریافت دعوت‌های جدید از قبل همین مقدار است.")
            return redirect("operations:dashboard")

        workshop.is_tender_available = available
        workshop.save(update_fields=["is_tender_available", "updated_at"])

        TenderAvailabilityLog.objects.create(
            organization=workshop,
            previous_available=previous_value,
            new_available=available,
            changed_by=request.user,
        )

    if available:
        messages.success(request, "دریافت دعوت‌های جدید برای این کارگاه فعال شد.")
    else:
        messages.success(request, "دریافت دعوت‌های جدید برای این کارگاه غیرفعال شد.")

    return redirect("operations:dashboard")


@login_required
@require_GET
def user_detail(request, user_id):
    _require_operations_access(request.user)

    User = get_user_model()
    viewed_user = get_object_or_404(User, pk=user_id)

    access_requests = viewed_user.access_requests.select_related(
        "reviewed_by", "created_organization", "created_membership"
    ).order_by("-created_at")

    organization_applications = viewed_user.organization_applications.select_related(
        "reviewed_by",
    ).order_by("-created_at")

    memberships = Membership.objects.filter(
        user=viewed_user,
    ).select_related(
        "organization", "role_fk"
    ).order_by("-joined_at")

    return render(request, "operations/user_detail.html", {
        "viewed_user": viewed_user,
        "access_requests": access_requests,
        "organization_applications": organization_applications,
        "memberships": memberships,
    })


@login_required
@require_GET
def access_request_detail(request, request_id):
    _require_operations_access(request.user)

    access_request = get_object_or_404(
        AccessRequest.objects.select_related(
            "user", "reviewed_by", "created_organization", "created_membership"
        ),
        pk=request_id,
    )
    return render(
        request,
        "operations/access_request_detail.html",
        {"item": access_request},
    )
