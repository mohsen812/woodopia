from django.db import transaction

from evaluation.services import evaluate_tender

from organizations.models import Membership

from .activity import record_tender_activity

from .models import (
    Tender,
    Bid,
    TenderAward,
    CustomerTenderSelection,
)


def get_active_membership(user, organization):
    return (
        Membership.objects
        .filter(
            user=user,
            organization=organization,
            status="active",
        )
        .select_related(
            "organization",
            "role_fk",
        )
        .first()
    )


def get_customer_membership(user, tender):

    customer = tender.project.customer

    if customer.organization_type != "customer":
        return None


    membership = get_active_membership(
        user,
        customer,
    )

    if membership:
        return membership


    if customer.owner_id == user.id:
        return True


    return None

def get_workshop_membership(user, workshop):
    if workshop.organization_type != "workshop":
        return None

    return get_active_membership(
        user,
        workshop,
    )


def award_tender(tender_id, bid_id, user, membership=None):
    tender = Tender.objects.select_related("project__customer").get(
        id=tender_id
    )
    bid = Bid.objects.select_related(
        "tender_round",
        "workshop",
    ).get(id=bid_id)

    customer_access = get_customer_membership(user, tender)
    if not customer_access:
        raise ValueError(
            "User is not authorized to award this tender."
        )

    if bid.tender_round.tender_id != tender.id:
        raise ValueError(
            "Bid does not belong to this tender."
        )

    if tender.status in {"awarded", "cancelled"}:
        raise ValueError("Tender cannot be awarded.")

    if tender.status != "revealed":
        raise ValueError("Tender is not revealed yet.")

    if TenderAward.objects.filter(tender=tender).exists():
        raise ValueError("Tender already has an award.")

    evaluation = evaluate_tender(tender.id)
    allowed_bid_ids = [
        item["bid_id"] for item in evaluation["results"][:3]
    ]

    if bid.id not in allowed_bid_ids:
        raise ValueError(
            "Selected bid is not available for award."
        )

    actor_membership = membership
    if actor_membership is None and isinstance(customer_access, Membership):
        actor_membership = customer_access

    with transaction.atomic():
        award = TenderAward.objects.create(
            tender=tender,
            bid=bid,
            awarded_by=user,
        )

        tender.status = "awarded"
        tender.save(update_fields=["status"])

        record_tender_activity(
            tender=tender,
            event_type="tender.awarded",
            actor=user,
            membership=actor_membership,
            audience="public",
            metadata={
                "stage": "award",
                "status": "awarded",
                "round_number": bid.tender_round.round_number,
                "selected_workshop_name": (
                    bid.workshop.name if bid.workshop else ""
                ),
            },
        )

        if bid.workshop_id:
            record_tender_activity(
                tender=tender,
                event_type="tender.workshop_awarded",
                actor=user,
                membership=actor_membership,
                audience="workshop",
                scope_organization_id=bid.workshop_id,
                metadata={
                    "stage": "award",
                    "status": "awarded",
                    "round_number": bid.tender_round.round_number,
                },
            )

    return award


def select_tender_bid(
    tender_id,
    bid_id,
    user,
    membership=None,
):
    with transaction.atomic():
        try:
            tender = (
                Tender.objects
                .select_for_update()
                .select_related("project__customer")
                .get(id=tender_id)
            )
        except Tender.DoesNotExist:
            raise ValueError("Tender does not exist.")

        try:
            bid = Bid.objects.select_related(
                "tender_round",
                "workshop",
            ).get(id=bid_id)
        except Bid.DoesNotExist:
            raise ValueError("Bid does not exist.")

        if bid.tender_round.tender_id != tender.id:
            raise ValueError(
                "Bid does not belong to this tender."
            )

        if tender.status != "revealed":
            raise ValueError(
                "Tender is not available for selection."
            )

        customer_access = get_customer_membership(user, tender)
        if not customer_access:
            raise ValueError(
                "User is not authorized to select this tender."
            )

        if TenderAward.objects.filter(tender=tender).exists():
            raise ValueError(
                "Tender already has a final award."
            )

        actor_membership = membership
        if actor_membership is None and isinstance(customer_access, Membership):
            actor_membership = customer_access

        selection = (
            CustomerTenderSelection.objects
            .select_for_update()
            .filter(tender=tender)
            .first()
        )

        if selection and selection.is_locked:
            if selection.bid_id != bid.id:
                raise ValueError(
                    "Customer selection is locked by the consultant."
                )
            return selection

        if selection is None:
            selection = CustomerTenderSelection.objects.create(
                tender=tender,
                bid=bid,
                selected_by=user,
                status="selected",
            )
        else:
            selection.bid = bid
            selection.selected_by = user
            selection.status = "selected"
            selection.save(
                update_fields=[
                    "bid",
                    "selected_by",
                    "status",
                    "updated_at",
                ]
            )

        record_tender_activity(
            tender=tender,
            event_type="tender.customer_selected_bid",
            actor=user,
            membership=actor_membership,
            audience="public",
            metadata={
                "stage": "selection",
                "status": "selected",
                "round_number": bid.tender_round.round_number,
                "selected_workshop_name": (
                    bid.workshop.name if bid.workshop else ""
                ),
            },
        )

        if bid.workshop_id:
            record_tender_activity(
                tender=tender,
                event_type="tender.workshop_selected",
                actor=user,
                membership=actor_membership,
                audience="workshop",
                scope_organization_id=bid.workshop_id,
                metadata={
                    "stage": "selection",
                    "status": "selected",
                    "round_number": bid.tender_round.round_number,
                },
            )

    return selection


from .permissions import get_bid_visibility_role
from .visibility import tender_is_revealed



def get_visible_bids(tender, role, workshop=None):
    if not tender_is_revealed(tender):
        raise ValueError("Tender results are not revealed yet.")

    visibility = get_bid_visibility_role(role)
    bids = Bid.objects.filter(tender_round__tender=tender)

    if visibility == "own":
        if not workshop:
            return bids.none()
        return bids.filter(workshop=workshop)

    if visibility == "top_3":
        from evaluation.services import evaluate_tender

        result = evaluate_tender(tender.id)
        ranked_bid_ids = [
            item["bid_id"]
            for item in result.get("results", [])[:3]
            if item.get("bid_id") is not None
        ]
        return bids.filter(id__in=ranked_bid_ids)

    if visibility == "all":
        return bids

    return bids.none()
