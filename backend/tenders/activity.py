from projects.activity_service import create_project_activity


def record_tender_activity(
    tender,
    event_type,
    actor=None,
    membership=None,
    audience="public",
    metadata=None,
    scope_organization_id=None,
):
    """
    Centralized audit event creation for tender lifecycle operations.

    audience:
      public     -> visible as a sanitized lifecycle event
      workshop   -> visible only to the owning workshop and consultant
      consultant -> visible only to consultant
    """
    if audience not in ("public", "workshop", "consultant"):
        raise ValueError("Invalid tender activity audience.")

    event_metadata = dict(metadata or {})

    if membership is not None:
        if actor is None:
            actor = membership.user
        elif actor.pk != membership.user_id:
            raise ValueError("Activity membership must belong to actor.")

        role_name = (
            membership.role_fk.name
            if membership.role_fk_id
            else membership.role
        )

        event_metadata["actor_context"] = {
            "membership_id": membership.pk,
            "role": str(role_name or "").strip().lower(),
            "membership_status": membership.status,
            "organization_id": membership.organization_id,
            "organization_name": membership.organization.name,
            "organization_type": membership.organization.organization_type,
        }

        organization_id = membership.organization_id
    else:
        organization_id = None

    if scope_organization_id is not None:
        organization_id = scope_organization_id

    event_metadata["_activity_scope"] = {
        "audience": audience,
        "organization_id": organization_id,
    }

    return create_project_activity(
        project=tender.project,
        event_type=event_type,
        actor=actor,
        metadata=event_metadata,
        membership=None,
    )
