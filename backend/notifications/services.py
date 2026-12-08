from organizations.models import Membership


AUDIENCE_CHOICES = {
    "all",
    "customer",
    "workshop",
    "designer",
    "consultant",
    "selected",
}


def get_recipient_queryset(audience, user_ids=None):
    """
    Return active memberships eligible to receive a notification.

    A user with multiple eligible memberships receives one recipient
    record for each membership.
    """
    if audience not in AUDIENCE_CHOICES:
        raise ValueError("Invalid notification audience.")

    memberships = Membership.objects.filter(
        status="active",
        organization__status="active",
        user__is_active=True,
    )

    if audience == "selected":
        if not user_ids:
            raise ValueError("At least one user must be selected.")

        try:
            normalized_ids = {int(user_id) for user_id in user_ids}
        except (TypeError, ValueError):
            raise ValueError("Invalid user selection.")

        if not normalized_ids:
            raise ValueError("At least one user must be selected.")

        memberships = memberships.filter(
            user_id__in=normalized_ids,
        )

    elif audience == "customer":
        memberships = memberships.filter(
            organization__organization_type="customer",
        )

    elif audience == "workshop":
        memberships = memberships.filter(
            organization__organization_type="workshop",
        )

    elif audience == "designer":
        memberships = memberships.filter(
            organization__organization_type="designer",
        )

    elif audience == "consultant":
        memberships = memberships.filter(
            organization__organization_type="company",
            role_fk__name="consultant",
        )

    return (
        memberships
        .select_related("user", "organization", "role_fk")
        .order_by("pk")
    )
