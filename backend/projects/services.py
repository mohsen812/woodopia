from django.db import transaction
from django.db.models import F, OuterRef, Subquery, DateTimeField
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from organizations.models import Membership

from .models import (
    Project,
    ProjectAssignment,
    ProjectActivity,
    ProjectAttachment,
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
