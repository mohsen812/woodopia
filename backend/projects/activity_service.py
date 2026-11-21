from .models import ProjectActivity


def create_project_activity(
    project,
    event_type,
    actor=None,
    metadata=None,
    membership=None,
):
    """
    Central entry point for project timeline and audit events.

    Membership must be passed explicitly because a user may belong
    to multiple organizations with different roles.
    """

    if metadata is None:
        event_metadata = {}
    elif isinstance(metadata, dict):
        event_metadata = dict(metadata)
    else:
        raise TypeError("Project activity metadata must be a dictionary.")

    if membership is not None:
        if actor is None:
            actor = membership.user
        elif actor.pk != membership.user_id:
            raise ValueError(
                "Activity membership must belong to the actor."
            )

        role_name = (
            membership.role_fk.name
            if membership.role_fk_id
            else membership.role
        )

        organization = membership.organization

        event_metadata["actor_context"] = {
            "membership_id": membership.pk,
            "role": role_name,
            "membership_status": membership.status,
            "organization_id": organization.pk,
            "organization_name": organization.name,
            "organization_type": organization.organization_type,
        }

    return ProjectActivity.objects.create(
        project=project,
        event_type=event_type,
        actor=actor,
        metadata=event_metadata,
    )
