from rest_framework import serializers
from django.db import transaction

from .services import get_project_progress
from workspace.services import get_active_membership

from .models import (
    Project,
    ProjectZone,
    ProjectVisual,
    ProjectItem,
    ProjectAttachment,
    ProjectActivity,
    ProjectAssignment,
    ProjectDesignerParticipation,
    ProjectDesignerCallRequest,
)

from .activity_service import create_project_activity

from tenders.models import SpecificationAttachment


# =====================================
# PROJECT VISUAL SERIALIZER
# =====================================

class ProjectVisualSerializer(serializers.ModelSerializer):

    class Meta:
        model = ProjectVisual
        fields = "__all__"


# =====================================
# PROJECT ATTACHMENT SERIALIZER
# =====================================

class ProjectAttachmentSerializer(serializers.ModelSerializer):

    class Meta:
        model = ProjectAttachment

        fields = [
            "id",
            "file",
            "file_type",
            "title",
            "description",
            "version",
            "created_at",
            "uploaded_by",
			"owner_role",
        ]

        read_only_fields = [
            "id",
            "version",
            "created_at",
            "uploaded_by",
            "owner_role",
        ]


class ProjectAttachmentCreateSerializer(serializers.ModelSerializer):

    class Meta:
        model = ProjectAttachment

        fields = [
            "id",
            "file",
            "file_type",
            "title",
            "description",
            "uploaded_by",
            "owner_role",
        ]

        read_only_fields = [
            "id",
            "uploaded_by",
            "owner_role",
        ]

class SpecificationAttachmentProjectSerializer(
    serializers.ModelSerializer
):

    uploaded_by_name = serializers.CharField(
        source="uploaded_by.username",
        read_only=True,
    )

    specification_title = serializers.CharField(
        source="specification.title",
        read_only=True,
    )


    class Meta:

        model = SpecificationAttachment

        fields = [
            "id",
            "file",
            "title",
            "specification_title",
            "uploaded_by_name",
            "created_at",
        ]
# =====================================
# PROJECT ZONE SERIALIZER
# =====================================

class ProjectZoneSerializer(serializers.ModelSerializer):

    visuals = serializers.SerializerMethodField()

    def get_visuals(self, obj):

        visuals = ProjectVisual.objects.filter(
            current_zone=obj
        )

        return ProjectVisualSerializer(
            visuals,
            many=True
        ).data

    class Meta:

        model = ProjectZone

        fields = [
            "id",
            "name",
            "code",
            "description",
            "x_position",
            "y_position",
            "order",
            "is_active",
            "visuals",
        ]


# =====================================
# PROJECT READ SERIALIZER
# =====================================
class ProjectItemSerializer(serializers.ModelSerializer):

    class Meta:
        model = ProjectItem
        fields = [
            "id",
            "name",
            "description",
            "quantity",
            "status",
        ]
class SpecificationAttachmentProjectSerializer(
    serializers.ModelSerializer
):

    uploaded_by_name = serializers.CharField(
        source="uploaded_by.username",
        read_only=True,
    )

    specification_title = serializers.CharField(
        source="specification.title",
        read_only=True,
    )

    class Meta:

        model = SpecificationAttachment

        fields = [
            "id",
            "file",
            "title",
            "uploaded_by_name",
            "specification_title",
            "created_at",
        ]    
class DesignerProjectSerializer(serializers.ModelSerializer):
    items = ProjectItemSerializer(many=True, read_only=True)
    zones = ProjectZoneSerializer(many=True, read_only=True)

    class Meta:
        model = Project
        fields = [
            "id",
            "title",
            "description",
            "required_delivery_days",
            "location",
            "status",
            "created_at",
            "updated_at",
            "items",
            "zones",
        ]


class ProjectFullSerializer(serializers.ModelSerializer):

    zones = ProjectZoneSerializer(
        many=True,
        read_only=True
    )

    attachments = ProjectAttachmentSerializer(
        many=True,
        read_only=True
    )
    progress = serializers.SerializerMethodField()
    last_activity_at = serializers.DateTimeField(read_only=True)
    can_request_designer_call = serializers.SerializerMethodField()
    can_request_customer_designer_call = serializers.SerializerMethodField()

    def get_can_request_customer_designer_call(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False

        membership = get_active_membership(request)
        if not membership or membership.status != "active":
            return False

        if (
            not membership.organization
            or membership.organization_id != obj.customer_id
            or membership.organization.status != "active"
            or not membership.user.is_active
        ):
            return False

        if obj.status in ("completed", "cancelled"):
            return False

        has_responsible_consultant = ProjectAssignment.objects.filter(
            project=obj,
            status="active",
            membership__status="active",
            membership__organization__organization_type="company",
            membership__organization__status="active",
            membership__role_fk__name="consultant",
            membership__user__is_active=True,
        ).exists()

        if not has_responsible_consultant:
            return False

        if ProjectDesignerParticipation.objects.filter(
            project=obj,
            status="active",
            participation_role="lead",
        ).exists():
            return False

        return not ProjectDesignerCallRequest.objects.filter(
            project=obj,
            status__in=("pending_review", "published"),
        ).exists()

    def get_can_request_designer_call(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False

        membership = get_active_membership(request)
        if not membership or membership.status != "active":
            return False

        role_name = (
            membership.role_fk.name
            if membership.role_fk_id else membership.role
        )
        if (
            role_name != "consultant"
            or membership.organization.organization_type != "company"
            or membership.organization.status != "active"
            or not membership.user.is_active
        ):
            return False

        return ProjectAssignment.objects.filter(
            project=obj,
            membership=membership,
            status="active",
        ).exists()


    def get_progress(self, obj):
        request = self.context.get("request")
        user = request.user if request else None

        return get_project_progress(
            project=obj,
            user=user,
        )

    specification_attachments = serializers.SerializerMethodField()
    
    items = ProjectItemSerializer(
        many=True,
        read_only=True
    )
    customer_name = serializers.CharField(
        source="customer.name",
        read_only=True
    )
    def get_specification_attachments(
        self,
        obj
    ):

        return SpecificationAttachmentProjectSerializer(
            SpecificationAttachment.objects.filter(
                specification__tender__project=obj
            ),
            many=True
        ).data
    
    class Meta:

        model = Project

        fields = [
            "id",
            "title",
            "description",
            "estimated_budget",
            "required_delivery_days",
            "location",
            "status",
            "created_at",
            "updated_at",
            "last_activity_at",
            "customer_name",
            "items",
            "zones",
            "attachments",
            "specification_attachments",
            "can_request_customer_designer_call",
			"progress",
			"can_request_designer_call",
        ]


class ConsultantProjectSerializer(ProjectFullSerializer):
    has_pending_designer_call = serializers.BooleanField(read_only=True)
    customer_username = serializers.CharField(
        source="created_by.username",
        read_only=True,
        allow_null=True,
    )

    class Meta(ProjectFullSerializer.Meta):
        fields = ProjectFullSerializer.Meta.fields + [
            "customer_username",
            "has_pending_designer_call",
        ]


# =====================================
# PROJECT CREATE SERIALIZER
# =====================================
class ProjectCreateSerializer(serializers.ModelSerializer):

    # Internal workspace/visual-engine value.
    # Customer UI does not expose this field.
    capacity_slot = serializers.IntegerField(
        write_only=True,
        required=False,
        default=1
    )

    class Meta:

        model = Project

        fields = [
            "id",
            "title",
            "description",
            "estimated_budget",
            "required_delivery_days",
            "capacity_slot",
        ]

        read_only_fields = [
            "id",
        ]

    @transaction.atomic
    def create(self, validated_data):

        # capacity_slot belongs to the internal visual engine.
        # It is not part of the Customer Create Project UI.
        capacity_slot = validated_data.pop(
            "capacity_slot",
            1
        )

        request = self.context.get("request")

        if not request or not request.user.is_authenticated:
            raise serializers.ValidationError(
                "Authentication is required to create a project."
            )

        from organizations.models import Membership

        customer_memberships = (
            Membership.objects
            .filter(
                user=request.user,
                status="active",
                organization__organization_type="customer",
                organization__status="active",
            )
            .select_related("organization")
        )

        customer_memberships = list(
            customer_memberships
        )

        if not customer_memberships:
            raise serializers.ValidationError(
                "No active customer workspace is available."
            )

        if len(customer_memberships) > 1:
            raise serializers.ValidationError(
                "Multiple active customer workspaces found. "
                "Please select a workspace before creating a project."
            )

        customer = customer_memberships[0].organization

        # ---------------------------------
        # Create Project
        # ---------------------------------

        project = Project.objects.create(
            customer=customer,
            created_by=request.user,
            status="draft",
            **validated_data
        )


        create_project_activity(
            project=project,
            event_type="project.created",
            actor=request.user,
            membership=customer_memberships[0],
        )

        # ---------------------------------
        # Initial Project Item
        # ---------------------------------

        ProjectItem.objects.create(
            project=project,
            name=project.title,
            description=project.description,
            quantity=1,
        )

        # ---------------------------------
        # Initial Customer Zone
        # ---------------------------------

        zone = ProjectZone.objects.create(
            project=project,
            name="Customer Zone",
            code="CUSTOMER",
            x_position=0,
            y_position=0
        )

        # ---------------------------------
        # Initial Project Visual
        # ---------------------------------

        ProjectVisual.objects.create(
            project=project,
            current_zone=zone,
            name="Initial Project Shape",
            shape_type="triangle",
            color="#8B4513",
            size=100,
            position_x=0,
            position_y=0,
            visual_data={
                "capacity_slot": capacity_slot,
                "engine_version": "phase_2"
            }
        )

        return project


# =====================================
# TENDER SELECT WINNER INPUT
# =====================================

class TenderSelectWinnerSerializer(serializers.Serializer):

    bid_id = serializers.IntegerField()


# =====================================
# CONSULTANT STANDARDIZATION
# =====================================

class ConsultantStandardizationSerializer(
    serializers.Serializer
):

    project_item_id = serializers.IntegerField(
        required=False
    )

    name = serializers.CharField(
        max_length=255
    )

    description = serializers.CharField(
        required=False,
        allow_blank=True
    )

    quantity = serializers.IntegerField(
        min_value=1,
        default=1
    )

    title = serializers.CharField(
        max_length=255
    )

    dimensions = serializers.CharField(
        required=False,
        allow_blank=True
    )

    material = serializers.CharField(
        required=False,
        allow_blank=True
    )

    technical_details = serializers.CharField(
        required=False,
        allow_blank=True
    )

    is_required = serializers.BooleanField(
        default=True
    )

class ProjectActivitySerializer(serializers.ModelSerializer):

    metadata = serializers.SerializerMethodField()
    actor_username = serializers.SerializerMethodField()
    actor_role = serializers.SerializerMethodField()

    class Meta:
        model = ProjectActivity
        fields = [
            "id",
            "event_type",
            "metadata",
            "actor_username",
            "actor_role",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def get_metadata(self, obj):
        metadata = obj.metadata if isinstance(obj.metadata, dict) else {}
        viewer_type = self.context.get("activity_viewer_type")
        scope = metadata.get("_activity_scope")

        if viewer_type == "consultant":
            return metadata

        # Preserve the existing attachment metadata policy.
        if obj.event_type in (
            "project.attachment_uploaded",
            "project.attachment_deleted",
        ):
            safe_keys = (
                ("source", "title", "file_type", "owner_role")
                if viewer_type == "workshop"
                else ("source",)
            )
            return {key: metadata[key] for key in safe_keys if key in metadata}

        if viewer_type == "workshop":
            if not isinstance(scope, dict):
                return {}
            audience = scope.get("audience")
            if audience == "public":
                safe_keys = ("stage", "round_number", "participants_count", "status")
            elif audience == "workshop":
                allowed_ids = {
                    str(value)
                    for value in self.context.get("activity_organization_ids", [])
                }
                if str(scope.get("organization_id")) not in allowed_ids:
                    return {}
                safe_keys = (
                    "round_number", "status", "review_status",
                    "decision", "public_alias", "rejection_reason",
                )
            else:
                return {}
        else:
            if isinstance(scope, dict) and scope.get("audience") != "public":
                return {}
            safe_keys = (
                "source", "stage", "round_number",
                "participants_count", "status",
                "selected_workshop_name",
            )

        return {key: metadata[key] for key in safe_keys if key in metadata}

    def get_actor_username(self, obj):
        if self.context.get("activity_viewer_type") != "consultant":
            return None
        return obj.actor.username if obj.actor else None

    def get_actor_role(self, obj):
        metadata = obj.metadata if isinstance(obj.metadata, dict) else {}
        actor_context = metadata.get("actor_context")
        if isinstance(actor_context, dict):
            role = actor_context.get("role")
            if role:
                return str(role).strip().lower()

        # Safe, deterministic fallback for legacy workflow events.
        legacy_roles = {
            "project.created": "customer",
            "project.sent_to_consultant": "customer",
            "project.consultant_claimed": "consultant",
            "project.consultant_reassigned": "staff",
        }
        return legacy_roles.get(obj.event_type, "")
