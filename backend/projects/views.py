from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from workspace.services import (
    get_active_membership,
    get_workspace_for_membership,
)

from .services import (
    get_consultant_projects,
    claim_project,
    get_consultant_dashboard_counts,
    annotate_project_last_activity,
    create_project_designer_call_request,
    approve_project_designer_call_request,
    reject_project_designer_call_request,
    view_designer_invitation,
    accept_designer_invitation,
    reject_designer_invitation,
)
from rest_framework.permissions import IsAuthenticated

from rest_framework import generics
from rest_framework.response import Response
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework import status
from django.shortcuts import get_object_or_404

from tenders.models import Tender, Bid, TenderParticipant
from organizations.models import Membership

from tenders.serializers import (
    TenderSerializer,
    CustomerTenderSerializer,
    PreRevealTenderRoundSerializer,
)
from tenders.services import select_tender_bid

from evaluation.services import evaluate_tender

from .activity_service import create_project_activity

from .models import (
    Project,
    ProjectVisual,
    ProjectAttachment,
    ProjectAssignment,
    ProjectItem,
    ProjectActivity,

    ProjectDesignerInvitation,
    ProjectDesignerParticipation,
    ProjectDesignerCallRequest,
)

from tenders.models import SpecificationAttachment

from tenders.models import ConsultantSpecification
from tenders.authorization import (
    has_consultant_tender_access,
    has_customer_tender_access,
)
from tenders.activity import record_tender_activity

from .services import send_project_to_consultant

from .serializers import (
    ProjectFullSerializer,
    ConsultantProjectSerializer,
    ProjectCreateSerializer,
    ProjectVisualSerializer,
    TenderSelectWinnerSerializer,
    ProjectAttachmentSerializer,
    ProjectAttachmentCreateSerializer,
    ConsultantStandardizationSerializer,
    ProjectActivitySerializer,
)



def get_unique_project_actor_membership(project, user, owner_role):
    """
    Return membership context only when exactly one active membership
    matches this actor, project and attachment role.
    This helper does not grant or change access.
    """
    if owner_role == "customer":
        memberships = Membership.objects.filter(
            user=user,
            organization=project.customer,
            status="active",
        )

    elif owner_role == "workshop":
        memberships = Membership.objects.filter(
            user=user,
            status="active",
            organization__organization_type="workshop",
            organization__tender_participations__tender__project=project,
        ).distinct()

    elif owner_role == "consultant":
        assignments = ProjectAssignment.objects.filter(
            project=project,
            membership__user=user,
            membership__status="active",
            membership__organization__status="active",
            status="active",
        ).select_related("membership__role_fk")

        matches = []
        for assignment in assignments:
            membership = assignment.membership
            role_name = (
                membership.role_fk.name
                if membership.role_fk_id
                else membership.role
            )
            if role_name == "consultant":
                matches.append(membership)

        return matches[0] if len(matches) == 1 else None

    elif owner_role == "designer":
        active_membership_ids = (
            ProjectDesignerParticipation.objects.filter(
                project=project,
                status="active",
                membership__user=user,
                membership__status="active",
                membership__organization__status="active",
                membership__organization__organization_type="designer",
                membership__user__is_active=True,
            ).filter(
                Q(membership__role_fk__name="designer")
                | Q(
                    membership__role_fk__isnull=True,
                    membership__role="designer",
                )
            ).values_list("membership_id", flat=True)
        )
        memberships = Membership.objects.filter(
            id__in=active_membership_ids,
        ).distinct()

    else:
        return None

    matches = list(memberships[:2])
    return matches[0] if len(matches) == 1 else None


def get_project_designer_access_state(project, user):
    """
    Return (is_designer_viewer, has_active_participation).
    Pending/viewed invitations grant read-only access.
    Active participation grants read access and designer file operations.
    """
    if not getattr(user, "is_active", False):
        return False, False

    valid_memberships = Membership.objects.filter(
        user=user,
        status="active",
        organization__status="active",
        organization__organization_type="designer",
        user__is_active=True,
    ).filter(
        Q(role_fk__name="designer")
        | Q(role_fk__isnull=True, role="designer")
    )

    active_participation = ProjectDesignerParticipation.objects.filter(
        project=project,
        membership__in=valid_memberships,
        status="active",
    ).exists()

    if active_participation:
        return True, True

    now = timezone.now()
    open_invitation = ProjectDesignerInvitation.objects.filter(
        project=project,
        membership__in=valid_memberships,
        status__in=["pending", "viewed"],
    ).filter(
        Q(response_deadline__isnull=True) |
        Q(response_deadline__gt=now)
    ).exists()

    return open_invitation, False


def get_project_file_access_queryset(user):
    if user.is_superuser or user.is_staff:
        return get_visible_projects(user)

    now = timezone.now()

    visible_ids = get_visible_projects(user).values("pk")

    consultant_ids = ProjectAssignment.objects.filter(
        membership__user=user,
        membership__status="active",
        membership__role_fk__name="consultant",
        status="active",
    ).values_list("project_id", flat=True)

    workshop_project_ids = TenderParticipant.objects.filter(
        organization__organization_type="workshop",
        organization__members__user=user,
        organization__members__status="active",
    ).values_list("tender__project_id", flat=True)

    designer_membership_filter = {
        "membership__user": user,
        "membership__status": "active",
        "membership__organization__organization_type": "designer",
        "membership__organization__status": "active",
        "membership__user__is_active": True,
        "project__status__in": [
            "draft",
            "consulting",
            "tender",
            "production",
        ],
    }

    designer_invitation_ids = (
        ProjectDesignerInvitation.objects.filter(
            **designer_membership_filter,
            status__in=["pending", "viewed"],
        )
        .filter(
            Q(membership__role_fk__name="designer")
            | Q(
                membership__role_fk__isnull=True,
                membership__role="designer",
            )
        )
        .filter(
            Q(response_deadline__isnull=True)
            | Q(response_deadline__gt=now)
        )
        .values_list("project_id", flat=True)
    )

    designer_participation_ids = (
        ProjectDesignerParticipation.objects.filter(
            **designer_membership_filter,
            status="active",
        )
        .filter(
            Q(membership__role_fk__name="designer")
            | Q(
                membership__role_fk__isnull=True,
                membership__role="designer",
            )
        )
        .values_list("project_id", flat=True)
    )

    return Project.objects.filter(
        Q(pk__in=visible_ids)
        | Q(pk__in=consultant_ids)
        | Q(pk__in=workshop_project_ids)
        | Q(pk__in=designer_invitation_ids)
        | Q(pk__in=designer_participation_ids)
    ).distinct()

def get_visible_projects(user):
    """
    Return projects visible to the current user.

    Staff/superuser:
        - projects created by the user
        - active customer projects

    Regular users:
        - projects belonging to active customer organizations
          where the user has an active membership.
    """

    if user.is_superuser or user.is_staff:

        return Project.objects.filter(
            Q(created_by=user)
            |
            Q(
                customer__organization_type="customer",
                customer__status="active",
            )
        ).distinct()

    return Project.objects.filter(
        customer__members__user=user,
        customer__members__status="active",
        customer__organization_type="customer",
        customer__status="active",
    ).distinct()
class ConsultantDashboardView(
    generics.GenericAPIView
):
    permission_classes = [
        IsAuthenticated
    ]

    def get(self, request):

        membership = (
            Membership.objects
            .filter(
                user=request.user,
                status="active",
                role_fk__name="consultant",
            )
            .first()
        )

        if not membership:
            return Response(
                {
                    "error": (
                        "User does not have "
                        "an active consultant membership."
                    )
                },
                status=403,
            )

        counts = get_consultant_dashboard_counts(
            membership
        )

        return Response(counts)
# =====================================
# CONSULTANT QUEUE
# =====================================

from organizations.models import Membership

from .services import (
    get_consultant_queue,
    claim_project,
)


class ConsultantQueueView(
    generics.ListAPIView
):
    permission_classes = [
        IsAuthenticated
    ]

    serializer_class = ConsultantProjectSerializer

    def get_queryset(self):

        membership = (
            Membership.objects
            .filter(
                user=self.request.user,
                status="active",
                role_fk__name="consultant",
            )
            .first()
        )

        if not membership:
            return Project.objects.none()

        return annotate_project_last_activity(
            get_consultant_queue()
        )


# =====================================
# CONSULTANT CLAIM
# =====================================

class ConsultantClaimView(
    generics.GenericAPIView
):
    permission_classes = [
        IsAuthenticated
    ]

    def post(self, request, pk):

        membership = (
            Membership.objects
            .filter(
                user=request.user,
                status="active",
                role_fk__name="consultant",
            )
            .first()
        )

        if not membership:
            return Response(
                {
                    "error": (
                        "User does not have "
                        "an active consultant membership."
                    )
                },
                status=403,
            )

        project = get_object_or_404(
            Project.objects.all(),
            id=pk,
        )

        try:

            assignment = claim_project(
                project=project,
                membership=membership,
            )

        except ValueError as exc:

            return Response(
                {
                    "error": str(exc)
                },
                status=400,
            )

        return Response(
            {
                "message": (
                    "Project claimed successfully."
                ),
                "project_id": project.id,
                "project_title": project.title,
                "assignment_id": assignment.id,
                "consultant": (
                    membership.user.username
                ),
            },
            status=200,
        )
# =====================================
# PROJECT LIST + CREATE
# =====================================
class ProjectListCreateView(
    generics.ListCreateAPIView
):

    queryset = Project.objects.all().order_by(
        "-created_at"
    )

    permission_classes = [
        IsAuthenticated
    ]

    def get_queryset(self):

        queryset = get_visible_projects(
            self.request.user
        ).order_by(
            "-created_at"
        )
        return annotate_project_last_activity(queryset)

    def get_serializer_class(self):

        if self.request.method == "POST":

            return ProjectCreateSerializer

        return ProjectFullSerializer

# =====================================
# PROJECT DETAIL
# =====================================
class ProjectDetailView(
    generics.RetrieveAPIView
):

    queryset = Project.objects.all()

    permission_classes = [
        IsAuthenticated
    ]

    serializer_class = ProjectFullSerializer

    def get_queryset(self):

        user = self.request.user

        # Staff / Superuser:
        # keep existing project visibility rules.
        if user.is_superuser or user.is_staff:
            return annotate_project_last_activity(
                get_visible_projects(user)
            )

        # Consultant:
        # only projects assigned to the consultant
        # through an active ProjectAssignment.
        consultant_projects = ProjectAssignment.objects.filter(
            membership__user=user,
            membership__status="active",
            membership__role_fk__name="consultant",
            status="active",
        ).values_list(
            "project_id",
            flat=True,
        )

        if consultant_projects.exists():
            return annotate_project_last_activity(
                Project.objects.filter(
                    id__in=consultant_projects
                )
            )

        # Customer / other regular users:
        # keep existing visibility rules.
        return annotate_project_last_activity(
            get_visible_projects(user)
        )

class ProjectActivityListView(generics.ListAPIView):
    serializer_class = ProjectActivitySerializer
    permission_classes = [IsAuthenticated]

    ATTACHMENT_EVENTS = (
        "project.attachment_uploaded",
        "project.attachment_deleted",
    )

    WORKFLOW_EVENTS = (
        "project.sent_to_consultant",
        "project.consultant_claimed",
        "project.consultant_reassigned",
    )

    def _get_activity_access(self, project):
        user = self.request.user

        assignments = ProjectAssignment.objects.filter(
            project=project,
            membership__user=user,
            membership__status="active",
            status="active",
        ).select_related("membership__role_fk")

        for assignment in assignments:
            membership = assignment.membership
            role_name = (
                membership.role_fk.name
                if membership.role_fk_id
                else membership.role
            )
            if role_name == "consultant":
                return "consultant", []

        if user.is_superuser or user.is_staff:
            if get_visible_projects(user).filter(pk=project.pk).exists():
                return "restricted", []
            return None, []

        if (
            project.customer.organization_type == "customer"
            and project.customer.status == "active"
            and Membership.objects.filter(
                user=user,
                organization=project.customer,
                status="active",
            ).exists()
        ):
            return "customer", []

        workshop_memberships = Membership.objects.filter(
            user=user,
            status="active",
            organization__organization_type="workshop",
            organization__status="active",
        ).select_related("organization")

        accepted_organization_ids = []
        for membership in workshop_memberships:
            accepted = TenderParticipant.objects.filter(
                tender__project=project,
                organization=membership.organization,
                response_status="accepted",
            ).exists()
            if accepted:
                accepted_organization_ids.append(
                    membership.organization_id
                )

        if accepted_organization_ids:
            return "workshop", accepted_organization_ids

        return None, []

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["activity_viewer_type"] = getattr(self, "activity_viewer_type", "restricted")
        context["activity_organization_ids"] = getattr(self, "activity_organization_ids", [])
        return context

    def get_queryset(self):
        project = Project.objects.filter(
            pk=self.kwargs["pk"]
        ).select_related("customer").first()

        if not project:
            self.activity_viewer_type = "restricted"
            self.activity_organization_ids = []
            return ProjectActivity.objects.none()

        viewer_type, organization_ids = self._get_activity_access(project)
        self.activity_viewer_type = viewer_type or "restricted"
        self.activity_organization_ids = organization_ids

        if viewer_type is None:
            return ProjectActivity.objects.none()

        activities = ProjectActivity.objects.filter(
            project=project
        ).select_related("actor").order_by("created_at", "id")

        if viewer_type != "workshop":
            return activities

        organization_ids = {str(value) for value in organization_ids}
        visible = []

        for activity in activities:
            metadata = activity.metadata if isinstance(activity.metadata, dict) else {}

            if activity.event_type in self.WORKFLOW_EVENTS:
                visible.append(activity)
                continue

            # Existing attachment visibility rules remain unchanged.
            if activity.event_type in self.ATTACHMENT_EVENTS:
                actor_context = metadata.get("actor_context")
                if not isinstance(actor_context, dict):
                    continue
                if str(actor_context.get("organization_id")) not in organization_ids:
                    continue
                if metadata.get("owner_role") != "workshop":
                    continue
                visible.append(activity)
                continue

            scope = metadata.get("_activity_scope")
            if not isinstance(scope, dict):
                continue

            audience = scope.get("audience")
            if audience == "public":
                visible.append(activity)
            elif audience == "workshop" and str(scope.get("organization_id")) in organization_ids:
                visible.append(activity)

        return visible


class ProjectMembersView(generics.GenericAPIView):
    """
    Role-aware project members, invitations and designer-call overview.
    Workshop identity is visible only after official ranking publication
    and only for the verified winning workshop.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        project = get_object_or_404(
            Project.objects.select_related("customer"),
            pk=pk,
        )
        membership = get_active_membership(request)
        if not membership:
            raise PermissionDenied("Select an active workspace first.")

        role_name = (
            membership.role_fk.name
            if membership.role_fk_id else membership.role
        )
        organization = membership.organization

        is_staff = bool(request.user.is_staff or request.user.is_superuser)
        is_customer = (
            organization_id := membership.organization_id
        ) == project.customer_id and (
            organization.organization_type == "customer"
            and organization.status == "active"
        )

        is_consultant = (
            role_name == "consultant"
            and organization.organization_type == "company"
            and organization.status == "active"
            and ProjectAssignment.objects.filter(
                project=project,
                membership=membership,
                status="active",
            ).exists()
        )

        participation = ProjectDesignerParticipation.objects.filter(
            project=project,
            membership=membership,
            status="active",
        ).first()

        is_designer = (
            role_name == "designer"
            and organization.organization_type == "designer"
            and organization.status == "active"
            and participation is not None
        )

        # A workshop is a valid project participant only if it is the
        # officially published winner after both commission checks.
        is_winning_workshop = False
        if (
            organization.organization_type == "workshop"
            and organization.status == "active"
        ):
            accepted_entries = TenderParticipant.objects.filter(
                tender__project=project,
                organization=organization,
                response_status="accepted",
            ).select_related("tender__winner_bid")

            for entry in accepted_entries:
                tender = entry.tender
                winner_bid = getattr(tender, "winner_bid", None)
                if (
                    tender.rankings_published_at
                    and tender.commission_check_1
                    and tender.commission_check_2
                    and winner_bid is not None
                    and winner_bid.workshop_id == organization.pk
                    and winner_bid.status == "selected"
                ):
                    is_winning_workshop = True
                    break

        staff_can_view = (
            is_staff
            and get_visible_projects(request.user).filter(
                pk=project.pk
            ).exists()
        )

        if not any((
            is_customer,
            is_consultant,
            is_designer,
            is_winning_workshop,
            staff_can_view,
        )):
            raise PermissionDenied(
                "You do not have access to this project's members."
            )

        members = []

        # Customer organization is a project member.
        if project.customer_id:
            members.append({
                "name": project.customer.name,
                "role_label": "مشتری",
                "status": "active",
            })

        # Only the assigned active consultant is listed.
        consultant_assignments = ProjectAssignment.objects.filter(
            project=project,
            status="active",
            membership__status="active",
            membership__organization__status="active",
            membership__role_fk__name="consultant",
        ).select_related(
            "membership__user",
            "membership__organization",
        )

        for assignment in consultant_assignments:
            user = assignment.membership.user
            members.append({
                "name": user.get_full_name() or user.username,
                "role_label": "مشاور مسئول",
                "status": "active",
            })

        # Active lead and collaborator designers.
        active_participations = (
            ProjectDesignerParticipation.objects.filter(
                project=project,
                status="active",
                membership__status="active",
                membership__organization__status="active",
                membership__user__is_active=True,
            ).select_related(
                "membership__user",
                "membership__organization",
            ).order_by(
                "-participation_role",
                "started_at",
            )
        )

        for item in active_participations:
            user = item.membership.user
            members.append({
                "name": user.get_full_name() or user.username,
                "role_label": (
                    "طراح مسئول"
                    if item.participation_role == "lead"
                    else "طراح همکار"
                ),
                "status": "active",
            })

        # Workshop names are never exposed before official publication.
        if is_winning_workshop:
            members.append({
                "name": organization.name,
                "role_label": "کارگاه منتخب",
                "status": "active",
            })
        elif staff_can_view:
            # Operations may inspect project participants, but this API
            # does not disclose unrevealed or unranked workshop identities.
            pass

        # A designer sees only their own invitation records.
        # Other authorized project participants can see invitation status.
        invitation_query = ProjectDesignerInvitation.objects.filter(
            project=project,
        ).select_related(
            "membership__user",
            "membership__organization",
        ).order_by("-created_at")

        if is_designer:
            invitation_query = invitation_query.filter(
                membership=membership
            )

        invitations = [{
            "id": item.pk,
            "name": (
                item.membership.user.get_full_name()
                or item.membership.user.username
            ),
            "status": item.status,
            "created_at": item.created_at,
            "response_deadline": item.response_deadline,
        } for item in invitation_query]

        # Pending-review requests are visible only to the assigned
        # consultant and to the original requester.
        call_query = ProjectDesignerCallRequest.objects.filter(
            project=project,
        ).select_related(
            "requester_membership__user",
            "requester_membership__organization",
            "reviewed_by",
            "reviewed_membership__role_fk",
        ).order_by("-created_at")

        if not is_consultant and not staff_can_view:
            call_query = call_query.filter(
                Q(status__in=("published", "rejected", "closed"))
                | Q(
                    requester_membership=membership,
                    status="pending_review",
                )
            )

        call_requests = [{
            "id": item.pk,
            "requester_name": (
                item.requester_membership.user.get_full_name()
                or item.requester_membership.user.username
            ),
            "requester_role": item.requester_role,
            "description": item.description,
            "status": item.status,
            "created_at": item.created_at,
            "reviewed_by_name": (
                (
                    item.reviewed_by.get_full_name()
                    or item.reviewed_by.username
                )
                if item.reviewed_by_id else ""
            ),
            "reviewed_role": (
                item.reviewed_membership.role_fk.name
                if (
                    item.reviewed_membership_id
                    and item.reviewed_membership.role_fk_id
                )
                else ""
            ),
            "reviewed_at": item.reviewed_at,
        } for item in call_query]

        # Historical items are restricted to this project and contain
        # no workshop identity data.
        history = []

        ended_participations = (
            ProjectDesignerParticipation.objects.filter(
                project=project,
                status="ended",
            ).select_related("membership__user")
            .order_by("-ended_at")
        )

        if is_designer:
            ended_participations = ended_participations.filter(
                membership=membership
            )

        for item in ended_participations:
            user = item.membership.user
            history.append({
                "name": user.get_full_name() or user.username,
                "role_label": (
                    "طراح مسئول سابق"
                    if item.participation_role == "lead"
                    else "طراح همکار سابق"
                ),
                "status": "ended",
                "date": item.ended_at,
            })

        historical_invitations = invitation_query.filter(
            status__in=("rejected", "expired", "closed")
        )
        for item in historical_invitations:
            history.append({
                "name": (
                    item.membership.user.get_full_name()
                    or item.membership.user.username
                ),
                "role_label": "دعوت‌نامه طراح",
                "status": item.status,
                "date": item.responded_at or item.updated_at,
            })

        historical_calls = call_query.filter(
            status__in=("rejected", "closed")
        )
        for item in historical_calls:
            history.append({
                "name": "درخواست همکاری با طراحان",
                "role_label": item.requester_role,
                "status": item.status,
                "date": item.reviewed_at or item.updated_at,
            })

        can_request_call = bool(
            is_customer or is_consultant or is_winning_workshop
        )

        return Response({
            "project_id": project.pk,
            "members": members,
            "invitations": invitations,
            "call_requests": call_requests,
            "history": history,
            "can_request_call": can_request_call,
            "viewer_role": (
                "operations" if staff_can_view
                else "consultant" if is_consultant
                else "customer" if is_customer
                else "workshop" if is_winning_workshop
                else "designer"
            ),
        })



# =====================================
# CONSULTANT STANDARDIZATION
# =====================================

class ConsultantStandardizationView(
    generics.GenericAPIView
):

    permission_classes = [
        IsAuthenticated
    ]

    serializer_class = (
        ConsultantStandardizationSerializer
    )

    def get_project(self):

        project_id = self.kwargs["pk"]

        user = self.request.user

        if user.is_superuser or user.is_staff:

            return get_object_or_404(
                Project.objects.all(),
                id=project_id,
            )


        return get_object_or_404(
            Project.objects.filter(
                Q(
                    assignments__membership__user=user,
                    assignments__membership__status="active",
                    assignments__membership__role_fk__name="consultant",
                    assignments__status="active",
                )
                |
                Q(
                    customer__members__user=user,
                    customer__members__status="active",
                )
				                |
                Q(
                    tenders__participants__organization__members__user=user,
                    tenders__participants__organization__members__status="active",
                    tenders__participants__organization__organization_type="workshop",
                )
            ).distinct(),
            id=project_id,
        )

    def get_or_create_draft_tender(
        self,
        project
    ):

        tender = (
            Tender.objects
            .filter(
                project=project,
				specifications__isnull=False,
            )
			.distinct()
            .order_by("-created_at")
            .first()
        )

        if tender:
            return tender

        return Tender.objects.create(
            project=project,
            title=project.title,
            description=project.description or "",
            status="draft",
        )

    def get(self, request, pk):

        project = self.get_project()

        tender = self.get_or_create_draft_tender(
            project
        )

        specifications = (
            tender.specifications
            .select_related(
                "project_item"
            )
        .prefetch_related(
            "attachments"
            )
        .order_by(
            "row_number"
            )
        )
        data = []

        for specification in specifications:

            item = specification.project_item

            data.append({
                "project_item_id": item.id,
                "specification_id": specification.id,
                
                "customer_review_status": (
                    specification.customer_review_status
                ),
                
                "name": item.name,
                "description": item.description,
                "quantity": item.quantity,
                "title": specification.title,
                "dimensions": specification.dimensions,
                "material": specification.material,
                "technical_details": (
                    specification.technical_details
                ),
                "is_required": (
                    specification.is_required
                ),
            })

        return Response({
            "project_id": project.id,
            "tender_id": tender.id,
            "tender_status": tender.status,
            
            "standardization_status":
                tender.standardization_status,
            
            "items": data,
        })

    def post(self, request, pk):

        project = self.get_project()

        serializer = (
            self.get_serializer(
                data=request.data
            )
        )

        serializer.is_valid(
            raise_exception=True
        )

        data = serializer.validated_data

        tender = self.get_or_create_draft_tender(
            project
        )

        project_item_id = data.get(
            "project_item_id"
        )

        if project_item_id:

            item = get_object_or_404(
                ProjectItem,
                id=project_item_id,
                project=project,
            )

        else:

            item = ProjectItem.objects.create(
                project=project,
                name=data["name"],
                description=data.get(
                    "description",
                    ""
                ),
                quantity=data.get(
                    "quantity",
                    1
                ),
            )

        specification = (
            item.consultant_specifications
            .filter(
                tender=tender
            )
            .first()
        )

        if specification:

            specification.title = data["title"]
            specification.dimensions = data.get(
                "dimensions",
                ""
            )
            specification.material = data.get(
                "material",
                ""
            )
            specification.description = data.get(
                "description",
                ""
            )
            specification.quantity = data.get(
                "quantity",
                1
            )
            specification.technical_details = (
                data.get(
                    "technical_details",
                    ""
                )
            )
            specification.is_required = data.get(
                "is_required",
                True
            )

            specification.save()

        else:

            last_specification = (
                tender.specifications
                .order_by("-row_number")
                .first()
            )

            next_row = 1

            if last_specification:
                next_row = (
                    last_specification.row_number
                    + 1
                )

            from tenders.models import (
                ConsultantSpecification
            )

            specification = (
                ConsultantSpecification.objects.create(
                    tender=tender,
                    project_item=item,
                    row_number=next_row,
                    title=data["title"],
                    dimensions=data.get(
                        "dimensions",
                        ""
                    ),
                    material=data.get(
                        "material",
                        ""
                    ),
                    description=data.get(
                        "description",
                        ""
                    ),
                    quantity=data.get(
                        "quantity",
                        1
                    ),
                    technical_details=data.get(
                        "technical_details",
                        ""
                    ),
                    is_required=data.get(
                        "is_required",
                        True
                    ),
                )
            )

        return Response(
            {
                "message": (
                    "Standardization saved successfully."
                ),
                "project_id": project.id,
                "tender_id": tender.id,
                "project_item_id": item.id,
                "specification_id": (
                    specification.id
                ),
            },
            status=status.HTTP_201_CREATED,
        )

class SendStandardizationToCustomerView(
    generics.GenericAPIView
):

    permission_classes = [
        IsAuthenticated
    ]

    def post(self, request, pk):
        project = get_object_or_404(Project, id=pk)

        tender = (
            Tender.objects
            .filter(project=project)
            .order_by("-created_at")
            .first()
        )

        if not tender:
            return Response(
                {"error": "Tender not found"},
                status=404
            )

        if not has_consultant_tender_access(request.user, tender):
            raise NotFound("Tender not found.")

        with transaction.atomic():
            tender = (
                Tender.objects
                .select_for_update()
                .select_related("project")
                .get(pk=tender.pk)
            )

            specifications = (
                ConsultantSpecification.objects
                .select_for_update()
                .filter(tender=tender)
            )

            for specification in specifications:
                if specification.customer_review_status == "revise":
                    specification.customer_review_status = "pending"
                    specification.customer_review_note = ""
                    specification.save(
                        update_fields=[
                            "customer_review_status",
                            "customer_review_note",
                        ]
                    )

            tender.standardization_status = "pending_customer"
            tender.save(update_fields=["standardization_status"])

            assignments = list(
                ProjectAssignment.objects
                .filter(
                    project=project,
                    membership__user=request.user,
                    membership__status="active",
                    membership__role_fk__name="consultant",
                    status="active",
                )
                .select_related(
                    "membership__role_fk",
                    "membership__organization",
                )[:2]
            )

            membership = (
                assignments[0].membership
                if len(assignments) == 1
                else None
            )

            record_tender_activity(
                tender,
                "standardization.sent_to_customer",
                actor=request.user,
                membership=membership,
                audience="public",
                metadata={
                    "stage": "standardization",
                    "status": "pending_customer",
                },
            )

        return Response(
            {
                "message": "Standardization sent to customer",
                "project_id": project.id,
                "tender_id": tender.id,
                "status": tender.standardization_status,
            }
        )

# =====================================
# CUSTOMER STANDARDIZATION VIEW
# =====================================

class CustomerStandardizationView(
    generics.GenericAPIView
):

    permission_classes = [
        IsAuthenticated
    ]

    def get_project(self):

        project_id = self.kwargs["pk"]

        user = self.request.user

        if user.is_superuser or user.is_staff:

            return get_object_or_404(
                Project.objects.all(),
                id=project_id,
            )

        return get_object_or_404(
            Project.objects.filter(
                customer__members__user=user,
                customer__members__status="active",
                customer__organization_type="customer",
                customer__status="active",
            ).distinct(),
            id=project_id,
        )


    def get_or_create_draft_tender(
        self,
        project
    ):

        tender = (
            Tender.objects
            .filter(
                project=project,
				specifications__isnull=False,
            )
			.distinct()
            .order_by("-created_at")
            .first()
        )

        if tender:
            return tender

        return Tender.objects.create(
            project=project,
            title=project.title,
            description=project.description or "",
            status="draft",
        )


    def get(self, request, pk):

        project = self.get_project()

        tender = self.get_or_create_draft_tender(
            project
        )

        specifications = (
            tender.specifications
            .select_related(
                "project_item"
            )
            .order_by(
                "row_number"
            )
        )

        items = []

        for specification in specifications:

            item = specification.project_item

            items.append({

                "id":
                    specification.id,

                "row_number":
                    specification.row_number,

                "name":
                    item.name,

                "title":
                    specification.title,
                
                "customer_review_status":
                    specification.customer_review_status,
                
                "dimensions":
                    specification.dimensions,

                "material":
                    specification.material,

                "quantity":
                    specification.quantity,

                "technical_details":
                    specification.technical_details,

                "customer_review_status":
                    specification.customer_review_status,

                "files": [
                    {
                        "id": attachment.id,
                        "file": attachment.file.url,
                        "title": attachment.title or "",
                    }
                    for attachment
                    in specification.attachments.all()
                ],

        })

        return Response({

            "project_id":
                project.id,

            "project_title":
                project.title,

            "tender_id":
                tender.id,

            "tender_status":
                tender.status,
            
            "standardization_status":
                tender.standardization_status,

            "items":
                items,

        })
class CustomerSpecificationReviewView(
    generics.GenericAPIView
):

    permission_classes = [
        IsAuthenticated
    ]

    def post(self, request, pk):
        specification = get_object_or_404(
            ConsultantSpecification.objects.select_related(
                "tender",
                "tender__project",
            ),
            id=pk,
        )

        status_value = request.data.get("status")

        if status_value not in ["approved", "revise"]:
            return Response(
                {"error": "Invalid status"},
                status=400
            )

        if not has_customer_tender_access(
            request.user,
            specification.tender,
        ):
            raise NotFound("Specification not found.")

        with transaction.atomic():
            specification = (
                ConsultantSpecification.objects
                .select_for_update()
                .select_related("tender", "tender__project")
                .get(pk=specification.pk)
            )

            specification.customer_review_status = status_value
            specification.customer_review_note = request.data.get("note", "")
            specification.save(
                update_fields=[
                    "customer_review_status",
                    "customer_review_note",
                ]
            )

            memberships = list(
                Membership.objects
                .filter(
                    user=request.user,
                    organization=specification.tender.project.customer,
                    status="active",
                )
                .select_related("role_fk", "organization")[:2]
            )

            membership = (
                memberships[0]
                if len(memberships) == 1
                else None
            )

            if status_value == "approved":
                event_type = "standardization.specification_approved"
                event_status = "approved"
            else:
                event_type = "standardization.specification_revision_requested"
                event_status = "revision_requested"

            record_tender_activity(
                specification.tender,
                event_type,
                actor=request.user,
                membership=membership,
                audience="public",
                metadata={
                    "stage": "standardization",
                    "status": event_status,
                },
            )

        return Response(
            {
                "id": specification.id,
                "status": specification.customer_review_status,
            }
        )

class CustomerStandardizationReviewView(
    generics.GenericAPIView
):

    permission_classes = [
        IsAuthenticated
    ]


    def post(self, request, pk):

        project = get_object_or_404(
            Project,
            id=pk
        )

        tender = (
            Tender.objects
            .filter(
                project=project
            )
            .order_by("-created_at")
            .first()
        )


        if not tender:
            return Response(
                {
                    "error":
                    "Tender not found"
                },
                status=404
            )


        status_value = request.data.get(
            "status"
        )


        if status_value not in [
            "approved",
            "revision_requested",
        ]:
            return Response(
                {
                    "error":
                    "Invalid status"
                },
                status=400
            )


        tender.standardization_status = (
            status_value
        )

        tender.save()


        return Response(
            {
                "project_id":
                    project.id,

                "tender_id":
                    tender.id,

                "standardization_status":
                    tender.standardization_status,
            }
        )

class CustomerStandardizationGlobalReviewView(
    generics.GenericAPIView
):

    permission_classes = [
        IsAuthenticated
    ]

    def post(self, request, pk):
        project = get_object_or_404(Project, id=pk)

        tender = (
            Tender.objects
            .filter(project=project)
            .order_by("-created_at")
            .first()
        )

        if not tender:
            return Response(
                {"error": "Tender not found"},
                status=404
            )

        status_value = request.data.get("status")

        if status_value not in ["approved", "revision_requested"]:
            return Response(
                {"error": "Invalid status"},
                status=400
            )

        if not has_customer_tender_access(request.user, tender):
            raise NotFound("Tender not found.")

        with transaction.atomic():
            tender = (
                Tender.objects
                .select_for_update()
                .select_related("project")
                .get(pk=tender.pk)
            )

            tender.standardization_status = status_value
            tender.save(update_fields=["standardization_status"])

            memberships = list(
                Membership.objects
                .filter(
                    user=request.user,
                    organization=project.customer,
                    status="active",
                )
                .select_related("role_fk", "organization")[:2]
            )

            membership = (
                memberships[0]
                if len(memberships) == 1
                else None
            )

            event_type = (
                "standardization.approved"
                if status_value == "approved"
                else "standardization.revision_requested"
            )

            record_tender_activity(
                tender,
                event_type,
                actor=request.user,
                membership=membership,
                audience="public",
                metadata={
                    "stage": "standardization",
                    "status": status_value,
                },
            )

        return Response(
            {
                "project_id": project.id,
                "tender_id": tender.id,
                "standardization_status": tender.standardization_status,
            }
        )

# =====================================
# PROJECT ATTACHMENTS
# =====================================

class ProjectAttachmentListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectAttachmentSerializer
    permission_classes = [IsAuthenticated]

    def get_project_queryset(self):
        return get_project_file_access_queryset(self.request.user)

    def get_project(self):
        return get_object_or_404(
            self.get_project_queryset(),
            id=self.kwargs["pk"],
        )

    def get_queryset(self):
        project = self.get_project()
        user = self.request.user

        queryset = ProjectAttachment.objects.filter(project=project)

        is_designer, has_active_participation = (
            get_project_designer_access_state(project, user)
        )

        if is_designer:
            allowed = Q(owner_role__in=["customer", "consultant", "workshop"])
            if has_active_participation:
                allowed |= Q(
                    owner_role="designer",
                    file_type="design",
                )
            queryset = queryset.filter(allowed)

        return queryset.order_by("-created_at")

    def perform_create(self, serializer):
        project = self.get_project()
        user = self.request.user

        if project.status in ("completed", "cancelled"):
            raise PermissionDenied(
                "بارگذاری فایل در پروژه بسته‌شده مجاز نیست."
            )

        is_designer, has_active_participation = (
            get_project_designer_access_state(project, user)
        )

        if is_designer:
            if not has_active_participation:
                raise PermissionDenied(
                    "طراح دعوت‌شده تا زمان پذیرش دعوت مجاز به بارگذاری فایل نیست."
                )

            owner_role = "designer"
            attachment = serializer.save(
                project=project,
                uploaded_by=user,
                owner_role=owner_role,
                file_type="design",
            )

        elif user.is_superuser or user.is_staff:
            owner_role = "company"
            attachment = serializer.save(
                project=project,
                uploaded_by=user,
                owner_role=owner_role,
            )

        else:
            workshop_access = TenderParticipant.objects.filter(
                tender__project=project,
                organization__organization_type="workshop",
                organization__members__user=user,
                organization__members__status="active",
            ).exists()

            if workshop_access:
                owner_role = "workshop"
            else:
                assignment = (
                    project.assignments.filter(
                        membership__user=user,
                        membership__status="active",
                        status="active",
                    )
                    .select_related(
                        "membership__role_fk",
                        "membership__organization",
                    )
                    .first()
                )

                if assignment:
                    role_name = (
                        assignment.membership.role_fk.name
                        if assignment.membership.role_fk
                        else ""
                    )
                    role_map = {
                        "customer": "customer",
                        "consultant": "consultant",
                        "workshop": "workshop",
                        "designer": "designer",
                        "company": "company",
                    }
                    owner_role = role_map.get(role_name, "customer")
                else:
                    owner_role = "customer"

            attachment = serializer.save(
                project=project,
                uploaded_by=user,
                owner_role=owner_role,
            )

        create_project_activity(
            project=project,
            event_type="project.attachment_uploaded",
            actor=user,
            membership=get_unique_project_actor_membership(
                project, user, owner_role
            ),
            metadata={
                "attachment_id": attachment.pk,
                "title": attachment.title or attachment.file.name,
                "file_type": attachment.file_type,
                "owner_role": owner_role,
            },
        )


class ProjectFileCenterView(generics.ListAPIView):
    serializer_class = ProjectAttachmentSerializer
    permission_classes = [IsAuthenticated]

    def get_project(self):
        return get_object_or_404(
            get_project_file_access_queryset(self.request.user),
            id=self.kwargs["pk"],
        )

    def get_queryset(self):
        project = self.get_project()
        user = self.request.user

        queryset = ProjectAttachment.objects.filter(
            project=project,
        ).select_related("uploaded_by")

        is_designer, has_active_participation = (
            get_project_designer_access_state(project, user)
        )

        if is_designer:
            allowed = Q(owner_role__in=["customer", "consultant", "workshop"])
            if has_active_participation:
                allowed |= Q(
                    owner_role="designer",
                    file_type="design",
                )
            queryset = queryset.filter(allowed)

        return queryset.order_by("-created_at")

    def list(self, request, *args, **kwargs):
        project = self.get_project()
        queryset = self.get_queryset()

        data = {
            "customer": [],
            "consultant": [],
            "workshop": [],
            "designer": [],
            "company": [],
        }

        serializer = self.get_serializer(queryset, many=True)

        for item, obj in zip(serializer.data, queryset):
            role = obj.owner_role
            if role in data:
                item["source"] = "project"
                data[role].append(item)

        is_designer, _ = get_project_designer_access_state(
            project,
            self.request.user,
        )
        if not is_designer:
            specification_attachments = (
                SpecificationAttachment.objects
                .filter(specification__tender__project=project)
                .select_related("uploaded_by", "specification")
                .order_by("-created_at")
            )

            for attachment in specification_attachments:
                data["consultant"].append({
                    "id": attachment.id,
                    "file": attachment.file.url if attachment.file else "",
                    "file_type": "document",
                    "title": attachment.title or "",
                    "description": "",
                    "version": 1,
                    "created_at": attachment.created_at,
                    "uploaded_by": attachment.uploaded_by_id,
                    "owner_role": "consultant",
                    "source": "standardization",
                    "specification_title": (
                        attachment.specification.title
                        if attachment.specification
                        else ""
                    ),
                })

        return Response(data)


class ProjectAttachmentDeleteView(
    generics.DestroyAPIView
):

    serializer_class = ProjectAttachmentSerializer

    permission_classes = [
        IsAuthenticated
    ]


    def get_queryset(self):

        return ProjectAttachment.objects.filter(
            uploaded_by=self.request.user
        )

    def perform_destroy(self, instance):
        with transaction.atomic():
            create_project_activity(
                project=instance.project,
                event_type="project.attachment_deleted",
                actor=self.request.user,
                membership=get_unique_project_actor_membership(
                    instance.project,
                    self.request.user,
                    instance.owner_role,
                ),
                metadata={
                    "attachment_id": instance.pk,
                    "title": instance.title or instance.file.name,
                    "file_type": instance.file_type,
                    "owner_role": instance.owner_role,
                },
            )
            super().perform_destroy(instance)

class DesignerProjectAttachmentDeleteView(generics.DestroyAPIView):
    serializer_class = ProjectAttachmentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        project = get_object_or_404(
            get_project_file_access_queryset(self.request.user),
            id=self.kwargs["project_id"],
        )

        if project.status in ("completed", "cancelled"):
            return ProjectAttachment.objects.none()

        is_designer, has_active_participation = (
            get_project_designer_access_state(project, self.request.user)
        )
        if not is_designer or not has_active_participation:
            return ProjectAttachment.objects.none()

        return ProjectAttachment.objects.filter(
            project=project,
            uploaded_by=self.request.user,
            owner_role="designer",
            file_type="design",
        )

    def perform_destroy(self, instance):
        with transaction.atomic():
            create_project_activity(
                project=instance.project,
                event_type="project.attachment_deleted",
                actor=self.request.user,
                membership=get_unique_project_actor_membership(
                    instance.project,
                    self.request.user,
                    "designer",
                ),
                metadata={
                    "attachment_id": instance.pk,
                    "title": instance.title or instance.file.name,
                    "file_type": instance.file_type,
                    "owner_role": "designer",
                },
            )
            super().perform_destroy(instance)


class WorkshopProjectAttachmentDeleteView(generics.DestroyAPIView):
    serializer_class = ProjectAttachmentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        project_id = self.kwargs["project_id"]
        user = self.request.user

        project = get_object_or_404(
            get_project_file_access_queryset(user),
            id=project_id,
        )

        is_workshop_participant = TenderParticipant.objects.filter(
            tender__project=project,
            organization__organization_type="workshop",
            organization__members__user=user,
            organization__members__status="active",
        ).exists()

        if not is_workshop_participant:
            return ProjectAttachment.objects.none()

        return ProjectAttachment.objects.filter(
            project=project,
            uploaded_by=user,
            owner_role="workshop",
        )

    def perform_destroy(self, instance):
        with transaction.atomic():
            create_project_activity(
                project=instance.project,
                event_type="project.attachment_deleted",
                actor=self.request.user,
                membership=get_unique_project_actor_membership(
                    instance.project,
                    self.request.user,
                    instance.owner_role,
                ),
                metadata={
                    "attachment_id": instance.pk,
                    "title": instance.title or instance.file.name,
                    "file_type": instance.file_type,
                    "owner_role": instance.owner_role,
                },
            )
            super().perform_destroy(instance)

# =====================================
# PROJECT TENDER
# =====================================

class ProjectTenderView(
    generics.GenericAPIView
):

    permission_classes = [
        IsAuthenticated
    ]

    def get_project(self):

        project_id = self.kwargs["pk"]

        user = self.request.user

        if user.is_superuser or user.is_staff:

            return get_object_or_404(
                Project.objects.all(),
                id=project_id,
            )

        return get_object_or_404(
            Project.objects.filter(
                Q(
                    assignments__membership__user=user,
                    assignments__membership__status="active",
                    assignments__membership__role_fk__name="consultant",
                    assignments__status="active",
                )
                |
                Q(
                    customer__members__user=user,
                    customer__members__status="active",
                    customer__organization_type="customer",
                    customer__status="active",
                )
                |
                Q(
                    tenders__participants__organization__members__user=user,
                    tenders__participants__organization__members__status="active",
                    tenders__participants__organization__organization_type="workshop",
                )
            ).distinct(),
            id=project_id,
        )

    def get(self, request, pk):

        from tenders.authorization import (
            is_manager,
            has_customer_tender_access,
            has_consultant_tender_access,
            has_workshop_tender_access,
        )
        from tenders.visibility import (
            tender_is_revealed,
            get_tender_visibility,
        )

        project = self.get_project()

        project_item = (
            project.items
            .order_by("id")
            .first()
        )

        if not project_item:
            raise NotFound(
                "No project item exists for this project."
            )

        tender = (
            Tender.objects
            .filter(project=project)
            .order_by("-created_at")
            .first()
        )

        if not tender:
            return Response({
                "project_id": project.id,
                "project_title": project.title,
                "tender": None,
                "evaluation": None,
                "ready": False,
                "message": (
                    "هنوز مناقصه‌ای برای این پروژه ایجاد نشده است."
                ),
            })

        manager_view = is_manager(request.user)

        active_membership = get_active_membership(request)
        active_workspace = None

        if active_membership:
            active_workspace = get_workspace_for_membership(
                active_membership
            )["workspace"]

        customer_access = has_customer_tender_access(
            request.user,
            tender,
        )
        consultant_access = has_consultant_tender_access(
            request.user,
            tender,
        )
        workshop_access = has_workshop_tender_access(
            request.user,
            tender,
        )

        customer_view = False
        consultant_view = False
        workshop_view = False

        if manager_view:
            customer_view = has_customer_tender_access(
                request.user,
                tender,
            )
            consultant_view = has_consultant_tender_access(
                request.user,
                tender,
            )
            workshop_view = has_workshop_tender_access(
                request.user,
                tender,
            )
        elif active_membership:
            if active_workspace == "customer":
                customer_view = (
                    customer_access
                    and active_membership.organization_id
                    == tender.project.customer_id
                )

            elif active_workspace == "consultant":
                consultant_view = (
                    consultant_access
                    and ProjectAssignment.objects.filter(
                        project=project,
                        membership=active_membership,
                        status="active",
                    ).exists()
                )

            elif active_workspace == "workshop":
                workshop_view = (
                    workshop_access
                    and tender.participants.filter(
                        organization=active_membership.organization,
                    ).exists()
                )

            if not (
                customer_view
                or consultant_view
                or workshop_view
            ):
                return Response(
                    {
                        "detail": (
                            "فضای کاری فعال به این مناقصه "
                            "دسترسی ندارد."
                        )
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

        else:
            available_views = []

            if customer_access:
                available_views.append("customer")

            if consultant_access:
                available_views.append("consultant")

            if workshop_access:
                available_views.append("workshop")

            if len(available_views) > 1:
                return Response(
                    {
                        "detail": (
                            "ابتدا فضای کاری فعال خود را انتخاب کنید."
                        )
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

            if not available_views:
                return Response(
                    {"detail": "دسترسی به این مناقصه مجاز نیست."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            customer_view = available_views[0] == "customer"
            consultant_view = available_views[0] == "consultant"
            workshop_view = available_views[0] == "workshop"

        revealed = tender_is_revealed(tender)

        if consultant_view:
            viewer_type = "consultant"
        elif workshop_view:
            viewer_type = "workshop"
        else:
            viewer_type = "customer"

        visibility = get_tender_visibility(
            tender,
            viewer_type,
        )
        if workshop_view:
            visibility["show_price"] = True
        if customer_view:
            from tenders.serializers import (
                AnonymousBidSerializer,
                CustomerPriceBidSerializer,
                CustomerRankedBidSerializer,
            )

            tender_data = CustomerTenderSerializer(tender).data
            customer_evaluation = (
                evaluate_tender(tender.id)
                if visibility.get("show_rank")
                else None
            )
            evaluation_by_bid_id = {
                result["bid_id"]: result
                for result in (customer_evaluation or {}).get("results", [])
                if result.get("bid_id") is not None
            }

            for round_data in tender_data.get("rounds", []):
                round_obj = tender.rounds.get(id=round_data["id"])
                visible_bids = round_obj.bids.filter(
                    status="submitted",
                ).exclude(
                    review_status="rejected",
                ).order_by("id")

                if (
                    visibility.get("show_rank")
                    and customer_evaluation
                    and customer_evaluation.get("round_id") == round_obj.id
                ):
                    bid_serializer = CustomerRankedBidSerializer(
                        visible_bids,
                        many=True,
                        context={
                            "evaluation_by_bid_id": evaluation_by_bid_id,
                        },
                    )
                elif visibility.get("show_price"):
                    bid_serializer = CustomerPriceBidSerializer(
                        visible_bids,
                        many=True,
                    )
                else:
                    bid_serializer = AnonymousBidSerializer(
                        visible_bids,
                        many=True,
                    )

                serialized_bids = list(bid_serializer.data)

                # Use the actual rank only after official ranking publication.
                if isinstance(getattr(bid_serializer, 'child', bid_serializer), CustomerRankedBidSerializer):
                    serialized_bids.sort(
                        key=lambda bid: (
                            bid.get("rank") is None,
                            bid.get("rank")
                            if bid.get("rank") is not None
                            else 10**9,
                        )
                    )

                round_data["bids"] = serialized_bids

        elif workshop_view:
            # A workshop must never receive competitors' bids.
            tender_data = TenderSerializer(tender).data

            if (
                active_membership
                and active_workspace == "workshop"
            ):
                workshop_ids = {
                    active_membership.organization_id
                }
            else:
                workshop_ids = set(
                    Membership.objects.filter(
                        user=request.user,
                        status="active",
                        organization__organization_type="workshop",
                        organization__tender_participations__tender=tender,
                    ).values_list(
                        "organization_id",
                        flat=True,
                    ).distinct()
                )

                if len(workshop_ids) != 1:
                    return Response(
                        {
                            "detail": (
                                "برای مشاهده پیشنهاد، "
                                "یک فضای کاری کارگاه مشخص انتخاب کنید."
                            )
                        },
                        status=status.HTTP_403_FORBIDDEN,
                    )

            for round_obj in tender_data.get("rounds", []):
                round_obj["bids"] = [
                    bid
                    for bid in round_obj.get("bids", [])
                    if bid.get("workshop") in workshop_ids
                ]

        elif consultant_view and not revealed:
            tender_data = TenderSerializer(tender).data

            for round_obj in tender_data.get("rounds", []):
                round_obj["bids"] = PreRevealTenderRoundSerializer(
                    tender.rounds.get(id=round_obj["id"])
                ).data["bids"]

        else:
            tender_data = TenderSerializer(tender).data

        # Commission workflow state is visible only to consultants.
        if consultant_view:
            tender_data.update({
                "preliminary_approved_at": tender.preliminary_approved_at,
                "commission_check_1": tender.commission_check_1,
                "commission_check_2": tender.commission_check_2,
                "rankings_published_at": tender.rankings_published_at,
            })

        # Customer selection is separate from the official tender award.
        from tenders.models import CustomerTenderSelection

        selection = (
            CustomerTenderSelection.objects
            .filter(tender=tender)
            .select_related("bid", "bid__workshop")
            .first()
        )

        selection_data = None
        if selection:
            selected_bid = selection.bid

            if consultant_view:
                selection_data = {
                    "bid_id": selected_bid.id,
                    "public_alias": selected_bid.public_alias,
                    "status": selection.status,
                    "selected_at": selection.selected_at.isoformat(),
                    "is_locked": selection.is_locked,
                    "workshop_name": (
                        selected_bid.workshop.name
                        if selected_bid.workshop
                        else None
                    ),
                    "workshop_id": selected_bid.workshop_id,
                }

            elif customer_view:
                selection_data = {
                    "bid_id": selected_bid.id,
                    "public_alias": selected_bid.public_alias,
                    "status": selection.status,
                    "selected_at": selection.selected_at.isoformat(),
                    "is_locked": selection.is_locked,
                }

            elif workshop_view:
                is_selected_for_this_workshop = (
                    bool(active_membership)
                    and active_workspace == "workshop"
                    and selected_bid.workshop_id
                    == active_membership.organization_id
                )

                selection_data = {
                    "is_selected_for_this_workshop":
                        is_selected_for_this_workshop,
                }

                if is_selected_for_this_workshop:
                    selection_data.update({
                        "bid_id": selected_bid.id,
                        "public_alias": selected_bid.public_alias,
                        "status": selection.status,
                        "selected_at": selection.selected_at.isoformat(),
                        "is_locked": selection.is_locked,
                    })

        tender_data["customer_selection"] = selection_data

        if not revealed:

            evaluation_data = None

        elif consultant_view:

            evaluation_data = evaluate_tender(
                tender.id
            )

        elif customer_view:

            if visibility.get("show_rank"):

                evaluation_data = evaluate_tender(
                    tender.id
                )

                if evaluation_data:
                    for result in evaluation_data.get("results", []):
                        if result.get("rank", 0) > 3:
                            result["workshop_name"] = None
                            result["workshop_id"] = None

                    results = evaluation_data.get("results", [])
                    winner = next(
                        (
                            result
                            for result in results
                            if result.get("rank") == 1
                        ),
                        None,
                    )

                    if "summary" in evaluation_data:
                        evaluation_data["summary"]["winner"] = (
                            winner.get("workshop_name")
                            if winner
                            else None
                        )

            else:

                evaluation_data = None

        else:

            evaluation_data = None


        return Response({
            "project_id": project.id,
            "project_title": project.title,
            "project_item_id": project_item.id,
            "project_item_name": project_item.name,
            "tender": tender_data,
            "evaluation": evaluation_data,
            "visibility": visibility,
            "ready": True,
        })
# =====================================
# PROJECT VISUAL LIST + CREATE
# =====================================

class ProjectVisualListCreateView(
    generics.ListCreateAPIView
):

    queryset = ProjectVisual.objects.all()

    serializer_class = ProjectVisualSerializer


# =====================================
# PROJECT VISUAL DETAIL
# =====================================

class ProjectVisualDetailView(
    generics.RetrieveUpdateDestroyAPIView
):

    queryset = ProjectVisual.objects.all()

    serializer_class = ProjectVisualSerializer
# =====================================
# PROJECT TENDER SELECT WINNER
# =====================================
class ProjectTenderSelectWinnerView(
    generics.GenericAPIView
):
    permission_classes = [
        IsAuthenticated
    ]

    serializer_class = TenderSelectWinnerSerializer

    def get_queryset(self):

        return get_visible_projects(
            self.request.user
        )

    def post(self, request, pk):
        project = self.get_object()

        tender = (
            Tender.objects
            .filter(
                project=project
            )
            .order_by("-created_at")
            .first()
        )


        if not tender:
            return Response(
                {"error": "No tender exists for this project."},
                status=404,
            )

        serializer = self.get_serializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        bid_id = serializer.validated_data[
            "bid_id"
        ]

        try:
            selection = select_tender_bid(
                tender_id=tender.id,
                bid_id=bid_id,
                user=request.user,
            )

        except ValueError as exc:
            return Response(
                {
                    "error": str(exc)
                },
                status=400,
            )

        return Response(
            {
                "message": (
                    "Tender bid selected successfully."
                ),
                "project_id": project.id,
                "tender_id": tender.id,
                "selection_id": selection.id,
                "selected_bid_id": selection.bid_id,
                "selected_workshop": (
                    selection.bid.workshop.name
                    if selection.bid.workshop
                    else None
                ),
                "status": selection.status,
            },
            status=200,
        )

        # =====================================
# SEND PROJECT TO CONSULTANT
# =====================================


class ProjectDesignerCallRequestListCreateView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        project = get_object_or_404(Project, pk=pk)
        membership = get_active_membership(request)
        if not membership:
            raise PermissionDenied("Select an active workspace first.")

        role_name = membership.role_fk.name if membership.role_fk_id else membership.role
        if (
            role_name != "consultant"
            or membership.organization.organization_type != "company"
            or not ProjectAssignment.objects.filter(
                project=project, membership=membership, status="active"
            ).exists()
        ):
            raise PermissionDenied(
                "Only the assigned project consultant can view these requests."
            )

        items = ProjectDesignerCallRequest.objects.filter(
            project=project, status="pending_review"
        ).select_related(
            "requester_membership__user",
            "requester_membership__organization",
        )

        return Response({"results": [{
            "id": item.pk,
            "project_id": item.project_id,
            "requester_role": item.requester_role,
            "requester_name": (
                item.requester_membership.user.get_full_name()
                or item.requester_membership.user.username
            ),
            "requester_username": item.requester_membership.user.username,
            "requester_organization": item.requester_membership.organization.name,
            "description": item.description,
            "status": item.status,
            "created_at": item.created_at,
        } for item in items]})

    def post(self, request, pk):
        project = get_object_or_404(Project, pk=pk)
        membership = get_active_membership(request)
        if not membership:
            raise PermissionDenied("Select an active workspace first.")

        description = request.data.get("description", "")
        if not isinstance(description, str):
            return Response(
                {"error": "Description must be a string."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            item = create_project_designer_call_request(
                project, membership, description
            )
        except ValueError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({
            "id": item.pk,
            "project_id": item.project_id,
            "requester_role": item.requester_role,
            "status": item.status,
            "description": item.description,
            "created_at": item.created_at,
        }, status=status.HTTP_201_CREATED)


class ProjectDesignerCallRequestReviewView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    action = None

    def post(self, request, pk, request_id):
        item = get_object_or_404(
            ProjectDesignerCallRequest, pk=request_id, project_id=pk
        )
        membership = get_active_membership(request)
        if not membership:
            raise PermissionDenied("Select an active workspace first.")

        try:
            if self.action == "approve":
                item = approve_project_designer_call_request(item, membership)
            else:
                reason = request.data.get("reason", "")
                if not isinstance(reason, str):
                    return Response(
                        {"error": "Reason must be a string."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                item = reject_project_designer_call_request(
                    item, membership, reason
                )
        except ValueError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({
            "id": item.pk,
            "project_id": item.project_id,
            "status": item.status,
            "reviewed_at": item.reviewed_at,
            "published_at": item.published_at,
            "rejection_reason": item.rejection_reason,
        })


class ApproveProjectDesignerCallRequestView(
    ProjectDesignerCallRequestReviewView
):
    action = "approve"


class RejectProjectDesignerCallRequestView(
    ProjectDesignerCallRequestReviewView
):
    action = "reject"


class DesignerInvitationAccessMixin:
    permission_classes = [IsAuthenticated]

    def get_designer_membership(self, request):
        membership = get_active_membership(request)
        if not membership:
            raise PermissionDenied("Select an active workspace first.")

        role_name = (
            membership.role_fk.name
            if membership.role_fk_id else membership.role
        )
        if (
            membership.status != "active"
            or role_name != "designer"
            or membership.organization.organization_type != "designer"
            or membership.organization.status != "active"
            or not membership.user.is_active
        ):
            raise PermissionDenied(
                "An active designer workspace is required."
            )
        return membership


class DesignerInvitationListView(DesignerInvitationAccessMixin, generics.GenericAPIView):
    def get(self, request):
        membership = self.get_designer_membership(request)

        invitations = (
            ProjectDesignerInvitation.objects
            .filter(
                membership=membership,
                status__in=("pending", "viewed"),
            )
            .select_related("project")
            .order_by("-created_at")
        )

        results = []

        for item in invitations:
            results.append({
                "id": item.pk,
                "invitation_id": item.pk,
                "participation_id": None,
                "project_id": item.project_id,
                "project_title": item.project.title,
                "project_description": item.project.description,
                "project_location": item.project.location,
                "project_status": item.project.status,
                "required_delivery_days": item.project.required_delivery_days,
                "request_description": item.request_description,
                "status": item.status,
                "participation_role": None,
                "participation_status": None,
                "created_at": item.created_at,
                "response_deadline": item.response_deadline,
            })

        active_participations = (
            ProjectDesignerParticipation.objects
            .filter(
                membership=membership,
                status="active",
            )
            .select_related("project", "invitation")
            .order_by("-started_at")
        )

        for participation in active_participations:
            project = participation.project

            results.append({
                "id": participation.invitation_id or participation.pk,
                "invitation_id": participation.invitation_id,
                "participation_id": participation.pk,
                "project_id": project.pk,
                "project_title": project.title,
                "project_description": project.description,
                "project_location": project.location,
                "project_status": project.status,
                "required_delivery_days": project.required_delivery_days,
                "request_description": (
                    participation.invitation.request_description
                    if participation.invitation_id
                    else ""
                ),
                "status": "accepted",
                "participation_role": participation.participation_role,
                "participation_status": participation.status,
                "created_at": participation.started_at,
                "response_deadline": None,
            })

        return Response({"results": results})

class DesignerInvitationActionView(
    DesignerInvitationAccessMixin,
    generics.GenericAPIView,
):
    action = None

    def post(self, request, invitation_id):
        membership = self.get_designer_membership(request)
        invitation = get_object_or_404(
            ProjectDesignerInvitation,
            pk=invitation_id,
            membership=membership,
        )

        try:
            if self.action == "view":
                result = view_designer_invitation(invitation, membership)
            elif self.action == "accept":
                result = accept_designer_invitation(invitation, membership)
            elif self.action == "reject":
                result = reject_designer_invitation(invitation, membership)
            else:
                raise ValueError("Unsupported invitation action.")
        except ValueError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        participation = result.get("participation")
        return Response({
            "id": result["invitation"].pk,
            "project_id": result["invitation"].project_id,
            "status": result["status"],
            "participation_role": (
                participation.participation_role
                if participation else None
            ),
        })


class ViewDesignerInvitationView(DesignerInvitationActionView):
    action = "view"


class AcceptDesignerInvitationView(DesignerInvitationActionView):
    action = "accept"


class RejectDesignerInvitationView(DesignerInvitationActionView):
    action = "reject"


class SendProjectToConsultantView(
    generics.GenericAPIView
):

    permission_classes = [
        IsAuthenticated
    ]

    def get_queryset(self):

        return get_visible_projects(
            self.request.user
        )

    def post(self, request, pk):

        project = get_object_or_404(
            self.get_queryset(),
            id=pk
        )

        try:

            actor_membership = get_unique_project_actor_membership(
                project,
                request.user,
                "customer",
            )

            send_project_to_consultant(
                project,
                actor=request.user,
                membership=actor_membership,
            )

        except ValueError as exc:

            return Response(
                {
                    "error": str(exc)
                },
                status=400,
            )


        return Response(
            {
                "message":
                    "Project sent to consultant queue.",
                "project_id":
                    project.id,
                "status":
                    project.status,
            }
        )

# =====================================
# CONSULTANT MY PROJECTS
# =====================================

class ConsultantMyProjectsView(
    generics.ListAPIView
):

    permission_classes = [
        IsAuthenticated
    ]

    serializer_class = ConsultantProjectSerializer


    def get_queryset(self):

        membership = (
            Membership.objects
            .filter(
                user=self.request.user,
                status="active",
                role_fk__name="consultant",
            )
            .first()
        )


        if not membership:
            return Project.objects.none()


        projects = get_consultant_projects(membership).annotate(
            has_pending_designer_call=Exists(
                ProjectDesignerCallRequest.objects.filter(
                    project=OuterRef("pk"),
                    status="pending_review",
                )
            )
        )
        return annotate_project_last_activity(projects)

