from django.shortcuts import render, redirect
from django.http import (
    JsonResponse,
    HttpResponseBadRequest,
    HttpResponseForbidden,
)
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.utils import timezone

from organizations.models import Membership
from projects.models import Project
from tenders.models import Tender, TenderParticipant, Bid

from .services import (
    get_workspace_identity,
    get_user_workspaces,
    get_active_membership,
    set_active_membership,
    clear_active_membership,
    get_workspace_for_membership,
)


def _get_workspace_template(workspace):
    """
    Return the existing template for a workspace type.
    """

    workspace_type = workspace.get("workspace")

    if workspace_type == "designer":
        return "workspace/designer/index.html"

    if workspace_type == "consultant":
        return "workspace/consultant/index.html"

    if workspace_type == "customer":
        return "workspace/customer/index.html"

    if workspace_type == "workshop":
        return "workspace/workshop/index.html"

    return None


def _render_active_workspace(request, membership):
    """
    Render the workspace represented by the active Membership.
    """

    workspace = get_workspace_for_membership(
        membership
    )

    template = _get_workspace_template(
        workspace
    )

    if not template:
        return None

    context = {}

    from member_pages.services import can_manage_member_page
    context["can_manage_member_page"] = can_manage_member_page(
        membership
    )

    # Shared workspace switcher context.
    workspaces = get_user_workspaces(request.user)
    workspace_counts = {}
    for item in workspaces:
        key = item.get("workspace")
        workspace_counts[key] = workspace_counts.get(key, 0) + 1

    workspace_labels = {
        "customer": "مشتری",
        "consultant": "مشاور",
        "workshop": "کارگاه",
        "designer": "طراح",
    }

    for item in workspaces:
        key = item.get("workspace")
        label = workspace_labels.get(key, key or "محیط کاری")
        if workspace_counts.get(key, 0) > 1:
            organization_name = item.get("organization_name")
            if organization_name:
                label = "{} · {}".format(label, organization_name)
        item["switcher_label"] = label

    context["workspace_switcher_items"] = workspaces
    context["active_workspace_membership_id"] = membership.id

    active_workspace_type = workspace.get("workspace")
    active_workspace_label = workspace_labels.get(
        active_workspace_type,
        active_workspace_type or "محیط کاری",
    )
    active_organization_name = workspace.get("organization_name")
    if active_organization_name:
        active_workspace_label = "{} · {}".format(
            active_workspace_label,
            active_organization_name,
        )
    context["active_workspace_label"] = active_workspace_label

    # Resolve the image and edit permission from the active workspace.
    active_role = (
        membership.role_fk.name
        if membership.role_fk
        else membership.role
    )

    if active_workspace_type == "customer":
        active_image = request.user.avatar
        can_manage_active_image = True
        active_image_label = "تصویر پروفایل"

    elif active_workspace_type == "workshop":
        active_image = membership.organization.logo
        can_manage_active_image = (
            membership.organization.owner_id == request.user.id
            or active_role in ("owner", "manager")
        )
        active_image_label = "لوگوی کارگاه"

    elif active_workspace_type in ("consultant", "designer"):
        active_image = membership.workspace_avatar
        can_manage_active_image = True
        active_image_label = "تصویر محیط کاری"

    else:
        active_image = None
        can_manage_active_image = False
        active_image_label = "تصویر محیط کاری"

    context["active_workspace_avatar_url"] = (
        active_image.url if active_image else ""
    )
    context["active_workspace_avatar_can_manage"] = (
        can_manage_active_image
    )
    context["active_workspace_avatar_label"] = active_image_label

    if workspace.get("workspace") == "workshop":
        role = (
            membership.role_fk.name
            if membership.role_fk
            else membership.role
        )
        context["workshop_organization"] = membership.organization
        context["workshop_tender_availability_can_manage"] = (
            membership.organization.owner_id == request.user.id
            or role in ("owner", "manager")
        )

        workshop_organization = membership.organization
        current_time = timezone.now()

        context["workshop_dashboard_counts"] = {
            "pending_invitations": (
                TenderParticipant.objects
                .filter(
                    organization=workshop_organization,
                    response_status="pending",
                )
                .count()
            ),
            "active_tenders": (
                Tender.objects
                .filter(
                    participants__organization=workshop_organization,
                    participants__response_status="accepted",
                    rounds__status="open",
                    status="open",
                )
                .filter(
                    Q(deadline__isnull=True)
                    | Q(deadline__gte=current_time)
                )
                .distinct()
                .count()
            ),
            "submitted_bids": (
                Bid.objects
                .filter(
                    workshop=workshop_organization,
                    status__in=[
                        "submitted",
                        "under_review",
                        "selected",
                    ],
                )
                .count()
            ),
        }

    if workspace.get("workspace") == "customer":
        from django.contrib.auth.forms import PasswordChangeForm
        from users.account_forms import CustomerProfileForm

        customer_organization = membership.organization

        context["customer_dashboard_counts"] = {
            "active_projects": (
                Project.objects
                .filter(customer=customer_organization)
                .exclude(status__in=["completed", "cancelled"])
                .count()
            ),
            "active_tenders": (
                Tender.objects
                .filter(
                    project__customer=customer_organization,
                    status="open",
                )
                .count()
            ),
            "contracts": 0,
            "new_messages": 0,
        }

        context["customer_profile_form"] = CustomerProfileForm(
            instance=request.user,
        )
        context["customer_password_form"] = PasswordChangeForm(
            user=request.user,
        )
        context["customer_memberships"] = (
            Membership.objects.filter(
                user=request.user,
                status="active",
            )
            .select_related("organization", "role_fk")
            .order_by("organization__name")
        )

    return render(
        request,
        template,
        context,
    )


@login_required
def workspace_page(request):
    """
    FEEMAAS workspace gateway and workspace entry point.
    """

    user = request.user

    # Staff and superusers keep the administration context.
    if user.is_superuser or user.is_staff:
        return redirect("/admin/")

    workspaces = get_user_workspaces(user)

    # No active Membership.
    if not workspaces:
        clear_active_membership(request)
        return redirect("/")

    # Try the Membership currently stored in the session.
    active_membership = get_active_membership(request)

    if active_membership:

        response = _render_active_workspace(
            request,
            active_membership,
        )

        if response is not None:
            return response

        clear_active_membership(request)

    # Exactly one active Membership:
    # select it automatically.
    if len(workspaces) == 1:

        membership = (
            Membership.objects
            .select_related(
                "organization",
                "role_fk",
            )
            .get(
                id=workspaces[0]["membership_id"],
                user=user,
                status="active",
            )
        )

        set_active_membership(
            request,
            membership,
        )

        response = _render_active_workspace(
            request,
            membership,
        )

        if response is not None:
            return response

        clear_active_membership(request)

        return redirect("/")

    # Multiple active Memberships:
    # require explicit user selection.
    return render(
        request,
        "workspace/index.html",
        {
            "workspaces": workspaces,
        },
    )


@login_required
def switch_workspace(request):
    """
    Switch the active workspace context.

    The Membership must belong to the current user and
    must still be active.
    """

    if request.method != "POST":
        return HttpResponseBadRequest(
            "Workspace switch requires POST."
        )

    membership_id = request.POST.get(
        "membership_id"
    )

    if not membership_id:
        return HttpResponseBadRequest(
            "membership_id is required."
        )

    try:
        membership = (
            Membership.objects
            .select_related(
                "organization",
                "role_fk",
            )
            .get(
                id=membership_id,
                user=request.user,
                status="active",
            )
        )
    except Membership.DoesNotExist:
        return HttpResponseForbidden(
            "Invalid workspace membership."
        )

    set_active_membership(
        request,
        membership,
    )

    response = _render_active_workspace(
        request,
        membership,
    )

    if response is not None:
        return response

    clear_active_membership(request)

    return HttpResponseBadRequest(
        "Unsupported workspace type."
    )


@login_required
def identity(request):

    data = get_workspace_identity(
        request.user,
        request,
    )

    return JsonResponse(
        data
    )
