from django.db import transaction
from django.db.models import Q
from django.db.models import F, OuterRef, Subquery, DateTimeField
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from organizations.models import Membership
from tenders.models import TenderParticipant

from .models import (
    Project,
    ProjectAssignment,
    ProjectActivity,
    ProjectAttachment,
    ProjectDesignerInvitation,
    ProjectDesignerParticipation,
    ProjectDesignerCallRequest,
)
from .activity_service import create_project_activity


def annotate_project_last_activity(queryset):
    """
    Annotate projects with their latest known activity timestamp.

    Uses correlated subqueries so project lists do not cause N+1 queries.
    Existing attachments are included even if they predate activity logging.
    """

    latest_activity = (
        ProjectActivity.objects
        .filter(project_id=OuterRef("pk"))
        .order_by("-created_at", "-pk")
        .values("created_at")[:1]
    )

    latest_attachment = (
        ProjectAttachment.objects
        .filter(project_id=OuterRef("pk"))
        .order_by("-created_at", "-pk")
        .values("created_at")[:1]
    )

    return queryset.annotate(
        last_activity_at=Greatest(
            F("updated_at"),
            Coalesce(
                Subquery(
                    latest_activity,
                    output_field=DateTimeField(),
                ),
                F("created_at"),
                output_field=DateTimeField(),
            ),
            Coalesce(
                Subquery(
                    latest_attachment,
                    output_field=DateTimeField(),
                ),
                F("created_at"),
                output_field=DateTimeField(),
            ),
            output_field=DateTimeField(),
        )
    )



def get_consultant_queue():
    """
    Return projects waiting for a consultant.

    A project is in the consultant queue when:
    - its status is consulting
    - it has no active assignment
    """

    return (
        Project.objects
        .filter(status="consulting")
        .exclude(
            assignments__status="active"
        )
        .distinct()
        .order_by("-created_at")
    )


@transaction.atomic
def send_project_to_consultant(project, actor=None, membership=None):
    """
    Move project into consultant queue.
    """

    if project.status != "draft":
        raise ValueError(
            "Only draft projects can be sent to consultant."
        )

    project.status = "consulting"

    project.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    create_project_activity(
        project=project,
        event_type="project.sent_to_consultant",
        actor=actor,
        membership=membership,
    )

    return project



@transaction.atomic
def claim_project(project, membership):
    """
    Assign a project to a consultant.

    The project row is locked to prevent concurrent claims.
    """

    project = Project.objects.select_for_update().get(
        pk=project.pk
    )

    if membership.status != "active":
        raise ValueError(
            "Consultant membership is not active."
        )

    if not membership.role_fk:
        raise ValueError(
            "Membership has no organization role."
        )

    if membership.role_fk.name != "consultant":
        raise ValueError(
            "Membership is not a consultant."
        )

    if project.status != "consulting":
        raise ValueError(
            "Project is not available for consultant review."
        )

    if ProjectAssignment.objects.filter(
        project=project,
        status="active",
    ).exists():
        raise ValueError(
            "Project has already been claimed."
        )

    assignment = ProjectAssignment.objects.create(
        project=project,
        membership=membership,
        assigned_by=None,
        status="active",
        started_at=timezone.now(),
    )

    create_project_activity(
        project=project,
        event_type="project.consultant_claimed",
        actor=membership.user,
        membership=membership,
    )

    return assignment


@transaction.atomic
def reassign_project_consultant(project, membership, operations_user):
    """
    Reassign a project to an active consultant membership.

    Historical assignments are never reactivated. Every real reassignment
    creates a new ProjectAssignment record.
    """

    project = Project.objects.select_for_update().get(pk=project.pk)

    allowed_statuses = ("consulting", "tender", "production")
    if project.status not in allowed_statuses:
        raise ValueError(
            "Consultant reassignment is not allowed for this project status."
        )

    membership = (
        Membership.objects
        .select_related("organization", "role_fk", "user")
        .get(pk=membership.pk)
    )

    if membership.status != "active":
        raise ValueError("Consultant membership is not active.")

    if not membership.role_fk or membership.role_fk.name != "consultant":
        raise ValueError("Selected membership is not a consultant.")

    if membership.organization.status != "active":
        raise ValueError("Consultant organization is not active.")

    current = (
        ProjectAssignment.objects
        .select_related("membership__user", "membership__organization")
        .filter(project=project, status="active")
        .first()
    )

    if current and current.membership_id == membership.pk:
        return current, False

    now = timezone.now()
    previous_metadata = None

    if current:
        previous_metadata = {
            "assignment_id": current.pk,
            "membership_id": current.membership_id,
            "user_id": current.membership.user_id,
            "organization_id": current.membership.organization_id,
        }
        current.status = "inactive"
        current.ended_at = now
        current.save(
            update_fields=["status", "ended_at", "updated_at"]
        )

    new_assignment = ProjectAssignment.objects.create(
        project=project,
        membership=membership,
        assigned_by=operations_user,
        status="active",
        started_at=now,
        ended_at=None,
    )

    create_project_activity(
        project=project,
        event_type="project.consultant_reassigned",
        actor=operations_user,
        metadata={
            "previous_assignment": previous_metadata,
            "new_assignment": {
                "assignment_id": new_assignment.pk,
                "membership_id": membership.pk,
                "user_id": membership.user_id,
                "organization_id": membership.organization_id,
            },
            "operations_user_id": operations_user.pk,
        },
    )

    return new_assignment, True



@transaction.atomic
def reassign_project_designer(project, membership, operations_user):
    """
    Assign or replace the lead designer of a project.

    Existing participation and invitation history are preserved.
    Active collaborators remain active.
    """
    project = Project.objects.select_for_update().get(pk=project.pk)

    allowed_statuses = ('draft', 'consulting', 'tender', 'production')
    if project.status not in allowed_statuses:
        raise ValueError(
            'Designer reassignment is not allowed for this project status.'
        )

    membership = _get_valid_designer_membership(membership)

    current_lead = (
        ProjectDesignerParticipation.objects
        .select_related('membership__user', 'membership__organization')
        .filter(
            project=project,
            status='active',
            participation_role='lead',
        )
        .first()
    )

    if current_lead and current_lead.membership_id == membership.pk:
        return current_lead, False

    target_participation = (
        ProjectDesignerParticipation.objects
        .select_for_update()
        .filter(
            project=project,
            membership=membership,
            status='active',
        )
        .first()
    )

    now = timezone.now()
    previous_metadata = None

    if current_lead:
        previous_metadata = {
            'participation_id': current_lead.pk,
            'membership_id': current_lead.membership_id,
            'user_id': current_lead.membership.user_id,
            'organization_id': current_lead.membership.organization_id,
            'invitation_id': current_lead.invitation_id,
        }
        current_lead.status = 'ended'
        current_lead.ended_at = now
        current_lead.save(
            update_fields=['status', 'ended_at', 'updated_at']
        )

    if target_participation:
        target_participation.participation_role = 'lead'
        target_participation.assigned_by = operations_user
        target_participation.ended_at = None
        target_participation.save(
            update_fields=[
                'participation_role',
                'assigned_by',
                'ended_at',
                'updated_at',
            ]
        )
        new_participation = target_participation
        action = 'promoted_collaborator'
    else:
        new_participation = ProjectDesignerParticipation.objects.create(
            project=project,
            membership=membership,
            participation_role='lead',
            status='active',
            assigned_by=operations_user,
        )
        action = 'new_participation'

    create_project_activity(
        project=project,
        event_type='project.designer_reassigned',
        actor=operations_user,
        metadata={
            'action': action,
            'previous_lead': previous_metadata,
            'new_lead': {
                'participation_id': new_participation.pk,
                'membership_id': membership.pk,
                'user_id': membership.user_id,
                'organization_id': membership.organization_id,
                'invitation_id': new_participation.invitation_id,
            },
            'operations_user_id': operations_user.pk,
            'reassigned_at': now.isoformat(),
        },
    )

    return new_participation, True


def get_consultant_projects(membership):
    """
    Return projects assigned to a consultant.
    """

    return (
        Project.objects
        .filter(
            assignments__membership=membership,
            assignments__status="active",
        )
        .distinct()
        .order_by("-assignments__started_at", "-created_at")
    )
def get_consultant_dashboard_counts(membership):
    """
    Return dashboard counts for a consultant.
    """

    queue_count = get_consultant_queue().count()

    my_projects_count = (
        Project.objects
        .filter(
            assignments__membership=membership,
            assignments__status="active",
        )
        .distinct()
        .count()
    )

    active_tenders_count = (
        Project.objects
        .filter(
            assignments__membership=membership,
            assignments__status="active",
            tenders__status__in=[
                "open",
                "closed",
                "revealed",
            ],
        )
        .distinct()
        .count()
    )

    return {
        "queue_count": queue_count,
        "my_projects_count": my_projects_count,
        "active_tenders_count": active_tenders_count,
    }

# =====================================
# PROJECT WORKFLOW V1
# =====================================

def get_project_progress(project, user=None):
    """
    Canonical Project Workflow V1.

    This service is the single backend source for project progress.
    It projects authoritative domain state into the 9 UX stages.
    """

    from django.utils import timezone

    from tenders.models import (
        Tender,
        CustomerTenderSelection,
    )

    stages = [
        {
            "key": "creation",
            "label": "ایجاد پروژه",
            "state": "upcoming",
            "icon": "creation",
            "action_required": False,
        },
        {
            "key": "consulting",
            "label": "مشاوره",
            "state": "upcoming",
            "icon": "consulting",
            "action_required": False,
        },
        {
            "key": "standardization",
            "label": "استانداردسازی",
            "state": "upcoming",
            "icon": "standardization",
            "action_required": False,
        },
        {
            "key": "tender",
            "label": "مناقصه",
            "state": "upcoming",
            "icon": "tender",
            "action_required": False,
        },
        {
            "key": "selection_payment",
            "label": "انتخاب / پرداخت",
            "state": "upcoming",
            "icon": "selection_payment",
            "action_required": False,
        },
        {
            "key": "production",
            "label": "تولید",
            "state": "upcoming",
            "icon": "production",
            "action_required": False,
        },
        {
            "key": "quality_control",
            "label": "کنترل کیفیت",
            "state": "upcoming",
            "icon": "quality_control",
            "action_required": False,
        },
        {
            "key": "shipping",
            "label": "ارسال",
            "state": "upcoming",
            "icon": "shipping",
            "action_required": False,
        },
        {
            "key": "delivery",
            "label": "تحویل / تأیید",
            "state": "upcoming",
            "icon": "delivery",
            "action_required": False,
        },
    ]

    next_action = {
        "required": False,
        "title": None,
        "action": None,
    }

    timing = {
        "type": None,
        "label": None,
        "value": None,
    }

    # ---------------------------------
    # Creation
    # ---------------------------------

    if project.status == "draft":
        stages[0]["state"] = "current"

        next_action = {
            "required": True,
            "title": "ارسال پروژه برای مشاوره",
            "action": "send_to_consultant",
        }

        current_stage = "creation"

    else:
        stages[0]["state"] = "completed"

        # ---------------------------------
        # Consulting
        # ---------------------------------

        stages[1]["state"] = "current"
        current_stage = "consulting"

        has_active_assignment = project.assignments.filter(
            status="active"
        ).exists()

        if not has_active_assignment:
            next_action = {
                "required": True,
                "title": "دریافت پروژه برای بررسی",
                "action": "claim_project",
            }

        # ---------------------------------
        # Standardization
        # ---------------------------------

        tender = (
            Tender.objects
            .filter(project=project)
            .order_by("-created_at")
            .first()
        )

        if (
            tender is not None
            and tender.standardization_status != "draft"
        ):
            stages[1]["state"] = "completed"
            stages[2]["state"] = "current"
            current_stage = "standardization"

            standardization_status = (
                tender.standardization_status or "draft"
            )

            if standardization_status == "pending_customer":
                stages[2]["state"] = "attention"

                next_action = {
                    "required": True,
                    "title": "بررسی و تأیید استانداردسازی",
                    "action": "review_standardization",
                }

            elif standardization_status == "revision_requested":
                stages[2]["state"] = "attention"

                next_action = {
                    "required": True,
                    "title": "اصلاح استانداردسازی",
                    "action": "revise_standardization",
                }

            elif standardization_status == "approved":
                stages[2]["state"] = "completed"

                # ---------------------------------
                # Tender
                # ---------------------------------

                stages[3]["state"] = "current"
                current_stage = "tender"

                if tender.status == "draft":
                    next_action = {
                        "required": True,
                        "title": "تنظیم و شروع مناقصه",
                        "action": "open_tender",
                    }

                elif tender.status == "open":
                    next_action = {
                        "required": False,
                        "title": "در انتظار پیشنهاد کارگاه‌ها",
                        "action": None,
                    }

                    if tender.deadline:
                        timing = {
                            "type": "deadline",
                            "label": "مهلت ارسال پیشنهاد",
                            "value": tender.deadline.isoformat(),
                        }

                elif tender.status == "closed":
                    next_action = {
                        "required": True,
                        "title": "ارزیابی پیشنهادها",
                        "action": "evaluate_tender",
                    }

                elif tender.status in ("revealed", "awarded"):
                    stages[3]["state"] = "completed"

                    # ---------------------------------
                    # Selection / Payment
                    # ---------------------------------

                    selection = (
                        CustomerTenderSelection.objects
                        .filter(tender=tender)
                        .first()
                    )

                    if selection is None:
                        stages[4]["state"] = "current"
                        current_stage = "selection_payment"

                        if tender.status == "revealed":
                            next_action = {
                                "required": True,
                                "title": "انتخاب پیشنهاد",
                                "action": "select_tender_bid",
                            }
                        else:
                            next_action = {
                                "required": False,
                                "title": "در انتظار تکمیل فرآیند انتخاب و پرداخت",
                                "action": None,
                            }

                    elif selection.status in (
                        "selected",
                        "consultant_verified",
                        "identity_revealed",
                    ):
                        stages[4]["state"] = "current"
                        current_stage = "selection_payment"

                        next_action = {
                            "required": True,
                            "title": "تکمیل فرآیند پرداخت",
                            "action": "complete_payment",
                        }

                    elif selection.status == "payment_pending":
                        stages[4]["state"] = "attention"
                        current_stage = "selection_payment"

                        next_action = {
                            "required": True,
                            "title": "تکمیل پرداخت",
                            "action": "complete_payment",
                        }

                    elif selection.status in (
                        "payment_confirmed",
                        "finalized",
                    ):
                        stages[4]["state"] = "completed"

                        # ---------------------------------
                        # Production
                        # ---------------------------------

                        stages[5]["state"] = "current"
                        current_stage = "production"

                    elif selection.status == "cancelled":
                        stages[4]["state"] = "blocked"
                        current_stage = "selection_payment"

                        next_action = {
                            "required": False,
                            "title": "فرآیند انتخاب لغو شده است",
                            "action": None,
                        }

        # ---------------------------------
        # Existing production / QC projection
        # ---------------------------------

        production_items = project.items.filter(
            status="production"
        ).exists()

        completed_items = project.items.filter(
            status="completed"
        ).exists()

        if production_items:
            stages[5]["state"] = "current"
            current_stage = "production"

            next_action = {
                "required": False,
                "title": "در حال تولید",
                "action": None,
            }

        elif completed_items and stages[5]["state"] == "upcoming":
            stages[5]["state"] = "completed"

    # ---------------------------------
    # Mark previous stages completed
    # ---------------------------------

    current_index = next(
        (
            index
            for index, stage in enumerate(stages)
            if stage["state"] in ("current", "attention", "blocked")
        ),
        None,
    )

    if current_index is not None:
        for index in range(current_index):
            if stages[index]["state"] == "upcoming":
                stages[index]["state"] = "completed"

    # ---------------------------------
    # Health
    # ---------------------------------


    health = "on_track"

    if any(stage["state"] == "blocked" for stage in stages):
        health = "blocked"
    elif any(stage["state"] == "attention" for stage in stages):
        health = "delayed"
    return {
        "current_stage": current_stage,
        "stages": stages,
        "next_action": next_action,
        "timing": timing,
        "health": health,
    }



# ---------------------------------------------------------------------
# Designer invitation workflow
# ---------------------------------------------------------------------

def _get_valid_designer_membership(membership):
    """
    Reload and validate an active designer membership.
    """

    if not membership or not getattr(membership, "pk", None):
        raise ValueError("Designer membership is required.")

    try:
        membership = (
            Membership.objects
            .select_related("user", "organization", "role_fk")
            .get(pk=membership.pk)
        )
    except Membership.DoesNotExist:
        raise ValueError("Designer membership does not exist.")

    if membership.status != "active":
        raise ValueError("Designer membership is not active.")

    if membership.organization.status != "active":
        raise ValueError("Designer organization is not active.")

    if membership.organization.organization_type != "designer":
        raise ValueError("Membership does not belong to a designer organization.")

    has_designer_role = (
        membership.role_fk.name == "designer"
        if membership.role_fk
        else membership.role == "designer"
    )
    if not has_designer_role:
        raise ValueError("Membership does not have the designer role.")

    if not membership.user.is_active:
        raise ValueError("Designer user account is inactive.")

    return membership


def _expire_designer_invitation(invitation, membership):
    """
    Mark an overdue invitation as expired and record the event.
    Must be called inside an atomic transaction.
    """

    invitation.status = "expired"
    invitation.responded_at = timezone.now()
    invitation.save(update_fields=[
        "status",
        "responded_at",
        "updated_at",
    ])

    create_project_activity(
        project=invitation.project,
        event_type="project.designer_invitation_expired",
        membership=membership,
        metadata={
            "invitation_id": invitation.pk,
        },
    )

    return {
        "status": "expired",
        "invitation": invitation,
        "participation": None,
    }


@transaction.atomic
def view_designer_invitation(invitation, membership):
    """
    Open an invitation without accepting or reserving the project.
    """

    membership = _get_valid_designer_membership(membership)

    project = Project.objects.select_for_update().get(
        pk=invitation.project_id
    )

    invitation = (
        ProjectDesignerInvitation.objects
        .select_for_update()
        .select_related("project")
        .get(pk=invitation.pk, project=project)
    )

    if invitation.membership_id != membership.pk:
        raise ValueError("This invitation belongs to another designer.")

    if invitation.status not in ("pending", "viewed"):
        return {
            "status": invitation.status,
            "invitation": invitation,
            "participation": None,
        }

    if (
        invitation.response_deadline
        and invitation.response_deadline <= timezone.now()
    ):
        return _expire_designer_invitation(invitation, membership)

    if project.status in ("completed", "cancelled"):
        invitation.status = "closed"
        invitation.responded_at = timezone.now()
        invitation.save(update_fields=[
            "status",
            "responded_at",
            "updated_at",
        ])

        create_project_activity(
            project=project,
            event_type="project.designer_invitation_closed",
            membership=membership,
            metadata={
                "invitation_id": invitation.pk,
                "reason": "project_terminal",
            },
        )

        return {
            "status": "closed",
            "invitation": invitation,
            "participation": None,
        }

    if invitation.status == "pending":
        invitation.status = "viewed"
        invitation.viewed_at = timezone.now()
        invitation.save(update_fields=[
            "status",
            "viewed_at",
            "updated_at",
        ])

        create_project_activity(
            project=project,
            event_type="project.designer_invitation_viewed",
            membership=membership,
            metadata={
                "invitation_id": invitation.pk,
            },
        )

    return {
        "status": invitation.status,
        "invitation": invitation,
        "participation": None,
    }


@transaction.atomic
def reject_designer_invitation(invitation, membership):
    """
    Reject an open invitation.
    """

    membership = _get_valid_designer_membership(membership)

    project = Project.objects.select_for_update().get(
        pk=invitation.project_id
    )

    invitation = (
        ProjectDesignerInvitation.objects
        .select_for_update()
        .get(pk=invitation.pk, project=project)
    )

    if invitation.membership_id != membership.pk:
        raise ValueError("This invitation belongs to another designer.")

    if invitation.status not in ("pending", "viewed"):
        return {
            "status": invitation.status,
            "invitation": invitation,
            "participation": None,
        }

    if (
        invitation.response_deadline
        and invitation.response_deadline <= timezone.now()
    ):
        return _expire_designer_invitation(invitation, membership)

    invitation.status = "rejected"
    invitation.responded_at = timezone.now()
    invitation.save(update_fields=[
        "status",
        "responded_at",
        "updated_at",
    ])

    create_project_activity(
        project=project,
        event_type="project.designer_invitation_rejected",
        membership=membership,
        metadata={
            "invitation_id": invitation.pk,
        },
    )

    return {
        "status": "rejected",
        "invitation": invitation,
        "participation": None,
    }


@transaction.atomic
def accept_designer_invitation(invitation, membership):
    """
    Atomically accept an invitation.

    Locking the project row serializes competing acceptance attempts.
    Only the first valid acceptance can create the lead participation.
    """

    membership = _get_valid_designer_membership(membership)

    project = Project.objects.select_for_update().get(
        pk=invitation.project_id
    )

    invitation = (
        ProjectDesignerInvitation.objects
        .select_for_update()
        .get(pk=invitation.pk, project=project)
    )

    if invitation.membership_id != membership.pk:
        raise ValueError("This invitation belongs to another designer.")

    if invitation.status == "accepted":
        participation = ProjectDesignerParticipation.objects.filter(
            invitation=invitation,
            status="active",
        ).first()

        return {
            "status": "accepted",
            "invitation": invitation,
            "participation": participation,
        }

    if invitation.status not in ("pending", "viewed"):
        return {
            "status": invitation.status,
            "invitation": invitation,
            "participation": None,
        }

    if (
        invitation.response_deadline
        and invitation.response_deadline <= timezone.now()
    ):
        return _expire_designer_invitation(invitation, membership)

    if project.status in ("completed", "cancelled"):
        invitation.status = "closed"
        invitation.responded_at = timezone.now()
        invitation.save(update_fields=[
            "status",
            "responded_at",
            "updated_at",
        ])

        create_project_activity(
            project=project,
            event_type="project.designer_invitation_closed",
            membership=membership,
            metadata={
                "invitation_id": invitation.pk,
                "reason": "project_terminal",
            },
        )

        return {
            "status": "closed",
            "invitation": invitation,
            "participation": None,
        }

    existing_lead = (
        ProjectDesignerParticipation.objects
        .select_for_update()
        .filter(
            project=project,
            status="active",
            participation_role="lead",
        )
        .first()
    )

    if existing_lead:
        invitation.status = "closed"
        invitation.responded_at = timezone.now()
        invitation.save(update_fields=[
            "status",
            "responded_at",
            "updated_at",
        ])

        create_project_activity(
            project=project,
            event_type="project.designer_invitation_closed",
            membership=membership,
            metadata={
                "invitation_id": invitation.pk,
                "reason": "project_already_assigned",
            },
        )

        return {
            "status": "already_assigned",
            "invitation": invitation,
            "participation": None,
        }

    invitation.status = "accepted"
    invitation.responded_at = timezone.now()
    invitation.save(update_fields=[
        "status",
        "responded_at",
        "updated_at",
    ])

    participation = ProjectDesignerParticipation.objects.create(
        project=project,
        membership=membership,
        invitation=invitation,
        participation_role="lead",
        status="active",
        assigned_by=membership.user,
    )

    create_project_activity(
        project=project,
        event_type="project.designer_invitation_accepted",
        membership=membership,
        metadata={
            "invitation_id": invitation.pk,
            "participation_id": participation.pk,
            "participation_role": "lead",
        },
    )

    competing_invitations = (
        ProjectDesignerInvitation.objects
        .select_for_update()
        .filter(
            project=project,
            status__in=("pending", "viewed"),
        )
        .exclude(pk=invitation.pk)
    )

    for other_invitation in competing_invitations:
        other_invitation.status = "closed"
        other_invitation.responded_at = timezone.now()
        other_invitation.save(update_fields=[
            "status",
            "responded_at",
            "updated_at",
        ])

        create_project_activity(
            project=project,
            event_type="project.designer_invitation_closed",
            membership=membership,
            metadata={
                "invitation_id": other_invitation.pk,
                "reason": "accepted_by_another_designer",
                "accepted_invitation_id": invitation.pk,
            },
        )

    published_requests = (
        ProjectDesignerCallRequest.objects
        .select_for_update()
        .filter(project=project, status="published")
    )

    for call_request in published_requests:
        call_request.status = "closed"
        call_request.save(update_fields=["status", "updated_at"])

        create_project_activity(
            project=project,
            event_type="project.designer_call_closed",
            membership=membership,
            metadata={
                "call_request_id": call_request.pk,
                "reason": "designer_accepted",
                "accepted_invitation_id": invitation.pk,
            },
        )

    # Refresh chat access only after the invitation transaction commits.
    # Local import avoids a module-level dependency cycle.
    from chat.services import refresh_project_chat_access

    transaction.on_commit(
        lambda project_id=project.pk, added_by=membership.user:
            refresh_project_chat_access(
                project_id,
                added_by=added_by,
            )
    )

    return {
        "status": "accepted",
        "invitation": invitation,
        "participation": participation,
    }

# ---------------------------------------------------------------------
# Public designer call-request workflow
# ---------------------------------------------------------------------

def _get_active_project_membership(membership):
    if not membership or not getattr(membership, "pk", None):
        raise ValueError("An active project membership is required.")

    try:
        membership = (
            Membership.objects
            .select_related("user", "organization", "role_fk")
            .get(pk=membership.pk)
        )
    except Membership.DoesNotExist:
        raise ValueError("Membership does not exist.")

    if membership.status != "active":
        raise ValueError("Membership is not active.")
    if membership.organization.status != "active":
        raise ValueError("Organization is not active.")
    if not membership.user.is_active:
        raise ValueError("User account is inactive.")

    return membership


def _get_project_consultant_membership(project, membership):
    membership = _get_active_project_membership(membership)

    if (
        not membership.role_fk
        or membership.role_fk.name != "consultant"
        or membership.organization.organization_type != "company"
    ):
        raise ValueError("An active consultant membership is required.")

    assigned = ProjectAssignment.objects.filter(
        project=project,
        membership=membership,
        status="active",
    ).exists()

    if not assigned:
        raise ValueError("Only the assigned project consultant can review this request.")

    return membership


def _get_designer_call_requester_role(project, membership):
    membership = _get_active_project_membership(membership)
    organization = membership.organization

    if organization_id := getattr(project, "customer_id", None):
        if organization.pk == organization_id:
            return membership, "customer"

    if organization.organization_type == "workshop":
        participates = TenderParticipant.objects.filter(
            tender__project=project,
            organization=organization,
            response_status="accepted",
        ).exists()

        if participates:
            return membership, "workshop"

    if organization.organization_type == "company":
        try:
            return _get_project_consultant_membership(
                project, membership
            ), "consultant"
        except ValueError:
            pass

    raise ValueError(
        "This membership is not authorized to request designers for this project."
    )


def _publish_project_designer_call(
    project, requester_membership, description=""
):
    if project.status in ("completed", "cancelled"):
        raise ValueError("Designer calls cannot be published for a closed project.")

    if ProjectDesignerParticipation.objects.filter(
        project=project,
        status="active",
        participation_role="lead",
    ).exists():
        raise ValueError("The project already has an active lead designer.")

    now = timezone.now()

    active_participation_memberships = (
        ProjectDesignerParticipation.objects
        .filter(project=project, status="active")
        .values("membership_id")
    )

    eligible_memberships = (
        Membership.objects
        .filter(
            status="active",
            organization__organization_type="designer",
            organization__status="active",
            user__is_active=True,
        )
        .filter(
            Q(role_fk__name="designer")
            | Q(role_fk__isnull=True, role="designer")
        )
        .exclude(pk__in=active_participation_memberships)
        .select_related("user", "organization", "role_fk")
        .distinct()
    )

    created_count = 0

    for designer_membership in eligible_memberships:
        existing = ProjectDesignerInvitation.objects.filter(
            project=project,
            membership=designer_membership,
            status__in=("pending", "viewed"),
        ).exists()

        if existing:
            continue

        ProjectDesignerInvitation.objects.create(
            project=project,
            membership=designer_membership,
            invited_by=requester_membership.user,
            inviter_role="consultant",
            request_description=(description or "").strip(),
        )
        created_count += 1

    return created_count


@transaction.atomic
def create_project_designer_call_request(project, membership, description=""):
    project = Project.objects.select_for_update().get(pk=project.pk)
    membership, requester_role = _get_designer_call_requester_role(
        project, membership
    )

    has_assigned_consultant = ProjectAssignment.objects.filter(
        project=project,
        status="active",
        membership__status="active",
        membership__organization__status="active",
        membership__role_fk__name="consultant",
        membership__user__is_active=True,
    ).exists()

    if not has_assigned_consultant:
        raise ValueError(
            "A project must have an assigned active consultant before a designer call."
        )

    if project.status in ("completed", "cancelled"):
        raise ValueError("Designer calls are unavailable for this project.")

    if ProjectDesignerParticipation.objects.filter(
        project=project,
        status="active",
        participation_role="lead",
    ).exists():
        raise ValueError("The project already has an active lead designer.")

    open_request = ProjectDesignerCallRequest.objects.filter(
        project=project,
        status__in=("pending_review", "published"),
    ).first()

    if open_request:
        raise ValueError("An open designer call request already exists.")

    direct_publish = requester_role == "consultant"

    call_request = ProjectDesignerCallRequest.objects.create(
        project=project,
        requester_membership=membership,
        requester_role=requester_role,
        description=(description or "").strip(),
        status="published" if direct_publish else "pending_review",
        reviewed_by=membership.user if direct_publish else None,
        reviewed_membership=membership if direct_publish else None,
        reviewed_at=timezone.now() if direct_publish else None,
        published_at=timezone.now() if direct_publish else None,
    )

    create_project_activity(
        project=project,
        event_type="project.designer_call_requested",
        membership=membership,
        metadata={
            "call_request_id": call_request.pk,
            "requester_role": requester_role,
            "status": call_request.status,
        },
    )

    if direct_publish:
        created_count = _publish_project_designer_call(
            project, membership, call_request.description
        )
        create_project_activity(
            project=project,
            event_type="project.designer_call_published",
            membership=membership,
            metadata={
                "call_request_id": call_request.pk,
                "invitations_created": created_count,
            },
        )

    return call_request


@transaction.atomic
def approve_project_designer_call_request(call_request, consultant_membership):
    project = Project.objects.select_for_update().get(
        pk=call_request.project_id
    )
    consultant_membership = _get_project_consultant_membership(
        project, consultant_membership
    )

    call_request = ProjectDesignerCallRequest.objects.select_for_update().get(
        pk=call_request.pk,
        project=project,
    )

    if call_request.status != "pending_review":
        raise ValueError("Only requests awaiting review can be approved.")

    now = timezone.now()
    call_request.status = "published"
    call_request.reviewed_by = consultant_membership.user
    call_request.reviewed_membership = consultant_membership
    call_request.reviewed_at = now
    call_request.published_at = now
    call_request.save(update_fields=[
        "status", "reviewed_by", "reviewed_membership",
        "reviewed_at", "published_at", "updated_at",
    ])

    created_count = _publish_project_designer_call(
        project, consultant_membership, call_request.description
    )

    create_project_activity(
        project=project,
        event_type="project.designer_call_approved",
        membership=consultant_membership,
        metadata={"call_request_id": call_request.pk},
    )
    create_project_activity(
        project=project,
        event_type="project.designer_call_published",
        membership=consultant_membership,
        metadata={
            "call_request_id": call_request.pk,
            "invitations_created": created_count,
        },
    )

    return call_request


@transaction.atomic
def reject_project_designer_call_request(
    call_request, consultant_membership, reason
):
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("A rejection reason is required.")

    project = Project.objects.select_for_update().get(
        pk=call_request.project_id
    )
    consultant_membership = _get_project_consultant_membership(
        project, consultant_membership
    )

    call_request = ProjectDesignerCallRequest.objects.select_for_update().get(
        pk=call_request.pk,
        project=project,
    )

    if call_request.status != "pending_review":
        raise ValueError("Only requests awaiting review can be rejected.")

    call_request.status = "rejected"
    call_request.reviewed_by = consultant_membership.user
    call_request.reviewed_membership = consultant_membership
    call_request.reviewed_at = timezone.now()
    call_request.rejection_reason = reason
    call_request.save(update_fields=[
        "status", "reviewed_by", "reviewed_membership",
        "reviewed_at", "rejection_reason", "updated_at",
    ])

    create_project_activity(
        project=project,
        event_type="project.designer_call_rejected",
        membership=consultant_membership,
        metadata={
            "call_request_id": call_request.pk,
            "reason": reason,
        },
    )

    return call_request

