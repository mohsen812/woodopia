from django.db.models import Q
from django.db import transaction
from django.utils import timezone

from decimal import Decimal, InvalidOperation

from .alias_generator import assign_bid_alias

from rest_framework import generics
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import ValidationError
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from organizations.models import (
    Organization,
    Membership,
)

from django.shortcuts import get_object_or_404
from django.db import transaction

from projects.models import Project, ProjectAssignment

from evaluation.services import evaluate_tender
from evaluation.reports import build_tender_report

from projects.views import get_visible_projects
from workspace.services import get_active_membership

from .visibility import tender_is_revealed
from .authorization import (
    get_participant_for_user,
    has_consultant_tender_access,
    has_customer_tender_access,
    has_workshop_tender_access,
)
from .services import (
    award_tender,
    select_tender_bid,
)
from .workflows import reveal_tender
from .activity import record_tender_activity

from .models import (
    Tender,
    TenderParticipant,
    TenderRound,
    PaymentSchedule,
    Bid,
    BidItem,
    CustomerTenderSelection,
    TenderAward,
    ConsultantSpecification,
    SpecificationAttachment,
)

from .serializers import (
    TenderSerializer,
    TenderParticipantSerializer,
    BidSerializer,
    AnonymousBidSerializer,
    ConsultantBidReviewSerializer,
    TenderRoundCreateSerializer,
    BidItemSerializer,
    PaymentScheduleSerializer,
    TenderAwardCreateSerializer,
    TenderAwardSerializer,
    TenderSelectBidSerializer,
    ConsultantSpecificationSerializer,
    SpecificationAttachmentSerializer,
    WorkshopTenderInvitationSerializer,
    CustomerPriceBidSerializer,
    CustomerRankedBidSerializer,
)


class TenderListCreateView(
    generics.ListCreateAPIView
):

    queryset = (
        Tender.objects
        .all()
        .order_by("-created_at")
    )

    serializer_class = TenderSerializer

    def perform_create(self, serializer):

        project = serializer.validated_data["project"]
        status = serializer.validated_data.get(
            "status",
            "draft",
        )

        with transaction.atomic():

            # Serialize tender creation for this project.
            Project.objects.select_for_update().get(
                pk=project.pk
            )

            if (
                status == "open"
                and Tender.objects.filter(
                    project_id=project.pk,
                    status="open",
                ).exists()
            ):
                raise ValidationError(
                    "برای این پروژه یک مناقصه فعال وجود دارد."
                )

            serializer.save()


class TenderDetailView(
    generics.RetrieveAPIView
):

    queryset = Tender.objects.all()

    serializer_class = TenderSerializer


# =====================================
# TENDER CONTROL ACCESS
# =====================================

class TenderControlAccessMixin:

    def get_tender(self):

        tender_id = self.kwargs["pk"]

        user = self.request.user

        if user.is_superuser or user.is_staff:

            return get_object_or_404(
                Tender.objects.select_related("project"),
                id=tender_id,
            )

        return get_object_or_404(
            Tender.objects.filter(
                Q(
                    project__assignments__membership__user=user,
                    project__assignments__membership__status="active",
                    project__assignments__membership__role_fk__name="consultant",
                    project__assignments__status="active",
                )
            ).distinct(),
            id=tender_id,
        )

# =====================================
# TENDER SETTINGS
# =====================================

class TenderSettingsView(
    TenderControlAccessMixin,
    generics.GenericAPIView
):

    permission_classes = [IsAuthenticated]

    def patch(self, request, *args, **kwargs):

        tender = self.get_tender()

        if tender.status != "draft":
            raise ValidationError(
                "تنظیمات مناقصه فقط در مرحله پیش‌نویس امکان‌پذیر است."
            )

        scheduled_start_at = request.data.get(
            "scheduled_start_at",
            tender.scheduled_start_at,
        )

        scheduled_end_at = request.data.get(
            "scheduled_end_at",
            tender.scheduled_end_at,
        )

        deadline = request.data.get(
            "deadline",
            tender.deadline,
        )

        round_count = request.data.get(
            "round_count",
            tender.round_count,
        )

        serializer = TenderSerializer(
            tender,
            data={
                "scheduled_start_at": scheduled_start_at,
                "scheduled_end_at": scheduled_end_at,
                "deadline": deadline,
                "round_count": round_count,
            },
            partial=True,
        )

        serializer.is_valid(raise_exception=True)

        validated = serializer.validated_data

        start_at = validated.get(
            "scheduled_start_at",
            tender.scheduled_start_at,
        )

        end_at = validated.get(
            "scheduled_end_at",
            tender.scheduled_end_at,
        )

        deadline_value = validated.get(
            "deadline",
            tender.deadline,
        )

        round_count_value = validated.get(
            "round_count",
            tender.round_count,
        )

        if start_at and end_at and start_at >= end_at:
            raise ValidationError({
                "scheduled_end_at":
                    "زمان پایان باید بعد از زمان شروع باشد."
            })

        if start_at and deadline_value:
            if deadline_value < start_at:
                raise ValidationError({
                    "deadline":
                        "مهلت ارسال پیشنهاد نمی‌تواند قبل از شروع مناقصه باشد."
                })

        if deadline_value and end_at:
            if deadline_value > end_at:
                raise ValidationError({
                    "deadline":
                        "مهلت ارسال پیشنهاد نمی‌تواند بعد از پایان مناقصه باشد."
                })

        if round_count_value is None or int(round_count_value) < 1:
            raise ValidationError({
                "round_count":
                    "تعداد دور مناقصه باید حداقل ۱ باشد."
            })

        tender.scheduled_start_at = start_at
        tender.scheduled_end_at = end_at
        tender.deadline = deadline_value
        tender.round_count = int(round_count_value)

        tender.save(
            update_fields=[
                "scheduled_start_at",
                "scheduled_end_at",
                "deadline",
                "round_count",
                "updated_at",
            ]
        )

        return Response({
            "status": "ok",
            "message": "تنظیمات مناقصه با موفقیت ذخیره شد.",
            "tender": TenderSerializer(tender).data,
        })

# =====================================
# START TENDER
# =====================================

class TenderStartView(
    TenderControlAccessMixin,
    generics.GenericAPIView,
):

    permission_classes = [
        IsAuthenticated
    ]

    def post(self, request, pk):

        with transaction.atomic():

            tender = (
                Tender.objects
                .select_for_update()
                .select_related("project")
                .get(id=pk)
            )

            # ---------------------------------
            # ACCESS CHECK
            # ---------------------------------

            controlled_tender = self.get_tender()

            if controlled_tender.id != tender.id:
                raise ValidationError(
                    "شما دسترسی کنترل این مناقصه را ندارید."
                )

            # ---------------------------------
            # STATUS CHECK
            # ---------------------------------

            if tender.status != "draft":

                raise ValidationError(
                    "فقط مناقصه در وضعیت پیش‌نویس قابل شروع است."
                )


            # ---------------------------------
            # PROJECT-LEVEL ACTIVE TENDER CHECK
            # ---------------------------------

            Project.objects.select_for_update().get(
                pk=tender.project_id
            )

            active_tender_exists = (
                Tender.objects
                .filter(
                    project_id=tender.project_id,
                    status="open",
                )
                .exclude(pk=tender.pk)
                .exists()
            )

            if active_tender_exists:

                raise ValidationError(
                    "برای این پروژه یک مناقصه فعال وجود دارد. "
                    "ابتدا آن را ببندید."
                )



            # ---------------------------------
            # STANDARDIZATION CHECK
            # ---------------------------------

            if tender.standardization_status != "approved":

                raise ValidationError(
                    "استانداردسازی هنوز توسط مشتری تأیید نشده است."
                )

            # ---------------------------------
            # PARTICIPANT CHECK
            # ---------------------------------

            participant_count = (
                TenderParticipant.objects
                .filter(tender=tender)
                .count()
            )

            if participant_count == 0:

                raise ValidationError(
                    "حداقل یک کارگاه باید برای مناقصه انتخاب شده باشد."
                )

            # ---------------------------------
            # ROUND 1
            # ---------------------------------

            active_round = (
                TenderRound.objects
                .filter(
                    tender=tender,
                    status="open",
                )
                .first()
            )

            if active_round:

                raise ValidationError(
                    "این مناقصه در حال حاضر یک دور فعال دارد."
                )

            round_one = (
                TenderRound.objects
                .filter(
                    tender=tender,
                    round_number=1,
                )
                .first()
            )

            if not round_one:

                round_one = TenderRound.objects.create(
                    tender=tender,
                    round_number=1,
                    status="open",
                    started_at=timezone.now(),
                )

            else:

                if round_one.status != "draft":

                    raise ValidationError(
                        "دور اول مناقصه قابل شروع مجدد نیست."
                    )

                round_one.status = "open"
                round_one.started_at = timezone.now()
                round_one.closed_at = None

                round_one.save(
                    update_fields=[
                        "status",
                        "started_at",
                        "closed_at",
                    ]
                )

            # ---------------------------------
            # OPEN TENDER
            # ---------------------------------

            tender.status = "open"

            tender.save(
                update_fields=[
                    "status",
                    "updated_at",
                ]
            )

            assignments = list(
                ProjectAssignment.objects
                .filter(
                    project=tender.project,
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
                "tender.started",
                actor=request.user,
                membership=membership,
                audience="public",
                metadata={
                    "stage": "tender",
                    "status": "open",
                    "round_number": 1,
                },
            )

        return Response({
            "status": "open",
            "message": "مناقصه با موفقیت شروع شد.",
            "tender": TenderSerializer(tender).data,
            "active_round_id": round_one.id,
        })


# =====================================
# CLOSE TENDER
# =====================================

class TenderCloseView(
    TenderControlAccessMixin,
    generics.GenericAPIView,
):

    permission_classes = [
        IsAuthenticated
    ]

    def post(self, request, pk):

        with transaction.atomic():

            tender = (
                Tender.objects
                .select_for_update()
                .select_related("project")
                .get(id=pk)
            )

            # ---------------------------------
            # ACCESS CHECK
            # ---------------------------------

            controlled_tender = self.get_tender()

            if controlled_tender.id != tender.id:
                raise ValidationError(
                    "شما دسترسی کنترل این مناقصه را ندارید."
                )

            # ---------------------------------
            # STATUS CHECK
            # ---------------------------------

            if tender.status != "open":

                raise ValidationError(
                    "فقط مناقصه فعال قابل پایان دادن است."
                )

            now = timezone.now()

            # ---------------------------------
            # CLOSE ACTIVE ROUND
            # ---------------------------------

            active_round = (
                TenderRound.objects
                .filter(
                    tender=tender,
                    status="open",
                )
                .order_by("-round_number")
                .first()
            )

            if active_round:

                active_round.status = "closed"
                active_round.closed_at = now

                active_round.save(
                    update_fields=[
                        "status",
                        "closed_at",
                    ]
                )

                Bid.objects.filter(
                    tender_round=active_round,
                    status="draft",
                ).update(
                    status="expired"
                )
            # ---------------------------------
            # CLOSE TENDER
            # ---------------------------------

            tender.status = "closed"
            tender.closed_at = now

            tender.save(
                update_fields=[
                    "status",
                    "closed_at",
                    "updated_at",
                ]
            )

        return Response({
            "status": "closed",
            "message": "مناقصه با موفقیت پایان یافت.",
            "tender": TenderSerializer(tender).data,
        })



class TenderParticipantListCreateView(
    generics.ListCreateAPIView
):

    serializer_class = TenderParticipantSerializer
    permission_classes = [IsAuthenticated]

    def get_tender(self):

        tender_id = self.kwargs["tender_id"]
        user = self.request.user

        if user.is_superuser or user.is_staff:
            return get_object_or_404(
                Tender.objects.select_related("project"),
                id=tender_id,
            )

        return get_object_or_404(
            Tender.objects.filter(
                Q(
                    project__assignments__membership__user=user,
                    project__assignments__membership__status="active",
                    project__assignments__membership__role_fk__name="consultant",
                    project__assignments__status="active",
                )
            ).distinct(),
            id=tender_id,
        )

    def get_queryset(self):

        tender = self.get_tender()

        return (
            TenderParticipant.objects
            .filter(tender=tender)
            .select_related(
                "tender",
                "organization",
            )
            .order_by("organization__name", "id")
        )

    def perform_create(self, serializer):

        with transaction.atomic():

            tender = (
                Tender.objects
                .select_for_update()
                .select_related("project")
                .get(pk=self.kwargs["tender_id"])
            )

            authorized_tender = self.get_tender()

            if authorized_tender.pk != tender.pk:
                raise ValidationError(
                    "شما مجاز به مدیریت این مناقصه نیستید."
                )

            if tender.status != "draft":
                raise ValidationError(
                    "انتخاب کارگاه‌ها فقط در مرحله پیش‌نویس مناقصه امکان‌پذیر است."
                )

            submitted_organization = serializer.validated_data.get(
                "organization"
            )

            if submitted_organization is None:
                raise ValidationError({
                    "organization": "انتخاب کارگاه الزامی است."
                })

            organization = (
                Organization.objects
                .select_for_update()
                .filter(pk=submitted_organization.pk)
                .first()
            )

            if organization is None:
                raise ValidationError({
                    "organization": "کارگاه انتخاب‌شده وجود ندارد."
                })

            if (
                organization.organization_type != "workshop"
                or organization.status != "active"
                or not organization.is_tender_available
            ):
                raise ValidationError({
                    "organization": (
                        "این کارگاه فعال نیست یا امکان دریافت دعوت مناقصه را ندارد."
                    )
                })

            if TenderParticipant.objects.filter(
                tender=tender,
                organization=organization,
            ).exists():
                raise ValidationError({
                    "organization": "این کارگاه قبلاً به مناقصه دعوت شده است."
                })

            serializer.save(
                tender=tender,
                organization=organization,
            )

            assignments = list(
                ProjectAssignment.objects
                .filter(
                    project=tender.project,
                    membership__user=self.request.user,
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
                "tender.workshops_invited",
                actor=self.request.user,
                membership=membership,
                audience="public",
                metadata={
                    "stage": "invitation",
                    "participants_count": 1,
                },
            )

    def create(self, request, *args, **kwargs):
        tender = self.get_tender()

        if tender.status != "draft":
            raise ValidationError(
                "انتخاب کارگاه‌ها فقط در مرحله پیش‌نویس مناقصه امکان‌پذیر است."
            )

        organizations = request.data.get("organizations")

        if organizations is None:
            return super().create(request, *args, **kwargs)

        if not isinstance(organizations, list):
            raise ValidationError({
                "organizations": "باید یک لیست از شناسه کارگاه‌ها ارسال شود."
            })

        try:
            organization_ids = [
                int(organization_id)
                for organization_id in organizations
            ]
        except (TypeError, ValueError):
            raise ValidationError({
                "organizations": "شناسه کارگاه‌ها باید عددی باشند."
            })

        organization_ids = list(dict.fromkeys(organization_ids))

        with transaction.atomic():
            tender = (
                Tender.objects
                .select_for_update()
                .select_related("project")
                .get(pk=tender.pk)
            )

            if tender.status != "draft":
                raise ValidationError(
                    "انتخاب کارگاه‌ها فقط در مرحله پیش‌نویس مناقصه امکان‌پذیر است."
                )

            before_count = TenderParticipant.objects.filter(
                tender=tender
            ).count()

            existing_ids = set(
                TenderParticipant.objects.filter(
                    tender=tender,
                    organization_id__in=organization_ids,
                ).values_list("organization_id", flat=True)
            )

            new_ids = [
                organization_id
                for organization_id in organization_ids
                if organization_id not in existing_ids
            ]

            new_workshops = list(
                Organization.objects.filter(
                    id__in=new_ids,
                    organization_type="workshop",
                    status="active",
                    is_tender_available=True,
                )
            )

            valid_new_ids = {
                workshop.id for workshop in new_workshops
            }

            invalid_ids = [
                organization_id
                for organization_id in new_ids
                if organization_id not in valid_new_ids
            ]

            if invalid_ids:
                raise ValidationError({
                    "organizations": (
                        "یک یا چند کارگاه برای دریافت دعوت جدید در دسترس نیستند."
                    )
                })

            TenderParticipant.objects.bulk_create(
                [
                    TenderParticipant(
                        tender=tender,
                        organization=workshop,
                    )
                    for workshop in new_workshops
                ],
                ignore_conflicts=True,
            )

            after_count = TenderParticipant.objects.filter(
                tender=tender
            ).count()

            created_count = max(0, after_count - before_count)

            if created_count:
                assignments = list(
                    ProjectAssignment.objects
                    .filter(
                        project=tender.project,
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
                    "tender.workshops_invited",
                    actor=request.user,
                    membership=membership,
                    audience="public",
                    metadata={
                        "stage": "invitation",
                        "participants_count": created_count,
                    },
                )

        participants = (
            TenderParticipant.objects
            .filter(tender=tender)
            .select_related("tender", "organization")
            .order_by("organization__name", "id")
        )

        return Response({
            "status": "ok",
            "message": "کارگاه‌های جدید اضافه شدند؛ دعوت‌های قبلی حفظ شدند.",
            "tender_id": tender.id,
            "participant_count": participants.count(),
            "participants": TenderParticipantSerializer(
                participants,
                many=True,
            ).data,
        })

class TenderParticipantResponseView(APIView):

    permission_classes = [
        IsAuthenticated
    ]

    def post(self, request, pk):
        response_status = request.data.get("response_status")

        if response_status not in ["accepted", "declined"]:
            raise ValidationError("وضعیت پاسخ معتبر نیست.")

        with transaction.atomic():
            participant = get_object_or_404(
                TenderParticipant.objects
                .select_for_update()
                .select_related("tender", "organization"),
                id=pk,
            )

            participant = get_participant_for_user(
                request.user,
                participant,
            )

            if participant is None:
                raise NotFound("Tender participant not found.")

            active_round = None

            if response_status == "accepted":
                active_round = (
                    TenderRound.objects
                    .filter(
                        tender=participant.tender,
                        status="open",
                    )
                    .order_by("round_number")
                    .first()
                )

                if active_round is None:
                    raise ValidationError(
                        "مهلت پاسخ و ارسال پیشنهاد به پایان رسیده است."
                    )

            participant.response_status = response_status
            participant.responded_at = timezone.now()

            participant.save(
                update_fields=[
                    "response_status",
                    "responded_at",
                ]
            )

            bid_id = None

            if response_status == "accepted":
                bid, created = Bid.objects.get_or_create(
                    tender_round=active_round,
                    workshop=participant.organization,
                    defaults={"status": "draft"},
                )
                bid_id = bid.id

            memberships = list(
                Membership.objects
                .filter(
                    user=request.user,
                    organization=participant.organization,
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
                "tender.invitation_accepted"
                if response_status == "accepted"
                else "tender.invitation_declined"
            )

            record_tender_activity(
                participant.tender,
                event_type,
                actor=request.user,
                membership=membership,
                audience="workshop",
                scope_organization_id=participant.organization_id,
                metadata={
                    "stage": "invitation",
                    "status": response_status,
                },
            )

        return Response({
            "status": "ok",
            "participant_id": participant.id,
            "response_status": participant.response_status,
            "bid_id": bid_id,
        })

class WorkshopTenderInvitationListView(
    generics.ListAPIView
):

    serializer_class = (
        WorkshopTenderInvitationSerializer
    )

    permission_classes = [
        IsAuthenticated
    ]

    def get_queryset(self):

        membership = get_active_membership(self.request)

        if (
            not membership
            or membership.organization.organization_type != "workshop"
        ):
            return TenderParticipant.objects.none()

        return (
            TenderParticipant.objects
            .filter(
                organization=membership.organization,
            )
            .select_related(
                "tender",
                "tender__project",
                "organization",
            )
            .order_by(
                "-invited_at"
            )
        )
class TenderRoundListCreateView(
    generics.ListCreateAPIView
):

    permission_classes = [
        IsAuthenticated
    ]

    serializer_class = TenderRoundCreateSerializer

    def get_tender(self):

        tender_id = self.kwargs["tender_id"]

        return get_object_or_404(
            Tender.objects.select_related(
                "project"
            ),
            id=tender_id,
        )

    def get_queryset(self):

        tender = self.get_tender()

        if not has_consultant_tender_access(
            self.request.user,
            tender,
        ):
            raise NotFound(
                "Tender not found."
            )

        return (
            TenderRound.objects
            .filter(tender=tender)
            .order_by("round_number")
        )

    def perform_create(self, serializer):

        tender = self.get_tender()

        if not has_consultant_tender_access(
            self.request.user,
            tender,
        ):
            raise NotFound(
                "Tender not found."
            )

        serializer.save(
            tender=tender
        )

class ConsultantSpecificationListCreateView(
    generics.ListCreateAPIView
):

    serializer_class = ConsultantSpecificationSerializer

    permission_classes = [
        IsAuthenticated
    ]

    def get_tender(self):

        tender_id = self.kwargs["tender_id"]

        return get_object_or_404(
            Tender.objects.select_related(
                "project"
            ),
            id=tender_id,
        )

    def get_queryset(self):

        tender = self.get_tender()

        if not has_consultant_tender_access(
            self.request.user,
            tender,
        ):
            raise NotFound(
                "Tender not found."
            )

        return (
            ConsultantSpecification.objects
            .filter(
                tender=tender
            )
            .order_by(
                "row_number"
            )
        )

    def perform_create(
        self,
        serializer
    ):

        tender = self.get_tender()

        if not has_consultant_tender_access(
            self.request.user,
            tender,
        ):
            raise NotFound(
                "Tender not found."
            )

        last_row = (
            ConsultantSpecification.objects
            .filter(
                tender=tender
            )
            .order_by(
                "-row_number"
            )
            .first()
        )

        next_row = 1

        if last_row:
            next_row = last_row.row_number + 1

        serializer.save(
            tender=tender,
            row_number=next_row,
        )

class WorkshopSpecificationListView(
    generics.ListAPIView
):

    serializer_class = ConsultantSpecificationSerializer

    permission_classes = [
        IsAuthenticated
    ]

    def get_tender(self):

        tender_id = self.kwargs["tender_id"]

        return get_object_or_404(
            Tender.objects.select_related(
                "project"
            ),
            id=tender_id,
        )

    def get_queryset(self):

        tender = self.get_tender()

        workshop_access = (
            TenderParticipant.objects
            .filter(
                tender=tender,
                organization__organization_type="workshop",
                response_status="accepted",
                organization__members__user=self.request.user,
                organization__members__status="active",
            )
            .exists()
        )

        if not workshop_access:
            raise NotFound(
                "Tender not found."
            )

        return (
            ConsultantSpecification.objects
            .filter(
                tender=tender
            )
            .order_by(
                "row_number"
            )
        )
class SpecificationAttachmentListCreateView(
    generics.ListCreateAPIView
):

    serializer_class = SpecificationAttachmentSerializer

    permission_classes = [
        IsAuthenticated
    ]

    def get_specification(self):

        specification = get_object_or_404(
            ConsultantSpecification.objects.select_related(
                "tender__project"
            ),
            id=self.kwargs["specification_id"],
        )

        user = self.request.user

        if user.is_superuser or user.is_staff:
            return specification

        project_access = Project.objects.filter(
            id=specification.tender.project_id
        ).filter(
            Q(
                assignments__membership__user=user,
                assignments__membership__status="active",
                assignments__status="active",
            )
            |
            Q(
                customer__members__user=user,
                customer__members__status="active",
            )
        ).exists()

        if project_access:
            return specification

        workshop_access = TenderParticipant.objects.filter(
            tender=specification.tender,
            organization__organization_type="workshop",
            organization__members__user=user,
            organization__members__status="active",
        ).exists()

        if workshop_access:
            return specification

        raise NotFound(
            "Specification not found."
        )
    def get_queryset(self):

        specification = self.get_specification()

        return (
            SpecificationAttachment.objects
            .filter(
                specification=specification
            )
            .select_related(
                "uploaded_by"
            )
            .order_by(
                "created_at"
            )
        )

    def perform_create(self, serializer):

        specification = self.get_specification()

        serializer.save(
            specification=specification,
            uploaded_by=self.request.user,
        )


class SpecificationAttachmentDeleteView(
    generics.DestroyAPIView
):

    serializer_class = SpecificationAttachmentSerializer

    permission_classes = [
        IsAuthenticated
    ]

    def get_specification(self):

        specification = get_object_or_404(
            ConsultantSpecification.objects.select_related(
                "tender__project"
            ),
            id=self.kwargs["specification_id"],
        )

        user = self.request.user

        if user.is_superuser or user.is_staff:
            return specification

        project_access = Project.objects.filter(
            id=specification.tender.project_id
        ).filter(
            Q(
                assignments__membership__user=user,
                assignments__membership__status="active",
                assignments__status="active",
            )
            |
            Q(
                customer__members__user=user,
                customer__members__status="active",
            )
        ).exists()

        if project_access:
            return specification

        workshop_access = TenderParticipant.objects.filter(
            tender=specification.tender,
            organization__organization_type="workshop",
            organization__members__user=user,
            organization__members__status="active",
        ).exists()

        if workshop_access:
            return specification

        raise NotFound(
            "Specification not found."
        )
    def get_queryset(self):

        specification = self.get_specification()

        return (
            SpecificationAttachment.objects
            .filter(
                specification=specification
            )
        )
class BidCreateView(
    generics.CreateAPIView
):

    queryset = Bid.objects.all()

    serializer_class = BidSerializer

    permission_classes = [
        IsAuthenticated
    ]

    def perform_create(
        self,
        serializer
    ):

        tender_round = serializer.validated_data[
            "tender_round"
        ]

        workshop = serializer.validated_data[
            "workshop"
        ]

        tender = tender_round.tender

        # ------------------------------------------
        # TENDER MUST BE OPEN
        # ------------------------------------------

        if tender.status != "open":

            raise ValidationError(
                "ثبت پیشنهاد فقط در زمان فعال بودن مناقصه امکان‌پذیر است."
            )


        # ------------------------------------------
        # ROUND MUST BE OPEN
        # ------------------------------------------

        if tender_round.status != "open":

            raise ValidationError(
                "ثبت پیشنهاد فقط در دور فعال مناقصه امکان‌پذیر است."
            )


        # ------------------------------------------
        # CURRENT USER MUST BELONG TO THIS WORKSHOP
        # ------------------------------------------

        membership_exists = (
            Membership.objects.filter(
                user=self.request.user,
                organization=workshop,
                status="active",
            )
            .exists()
        )

        if not membership_exists:

            raise ValidationError(
                "شما عضو فعال این کارگاه نیستید."
            )


        # ------------------------------------------
        # WORKSHOP MUST BE A TENDER PARTICIPANT
        # ------------------------------------------

        participant_exists = (
            TenderParticipant.objects.filter(
                tender=tender,
                organization=workshop,
            )
            .exists()
        )

        if not participant_exists:

            raise ValidationError(
                "این کارگاه در این مناقصه شرکت داده نشده است."
            )


        # ------------------------------------------
        # DEADLINE
        # ------------------------------------------

        if (
            tender.deadline
            and timezone.now() > tender.deadline
        ):

            raise ValidationError(
                "مهلت ارسال پیشنهاد به پایان رسیده است."
            )


        # ------------------------------------------
        # ONE BID PER WORKSHOP / ROUND
        # ------------------------------------------

        existing_bid = (
            Bid.objects.filter(
                tender_round=tender_round,
                workshop=workshop,
            )
            .exists()
        )

        if existing_bid:

            raise ValidationError(
                "این کارگاه قبلاً برای این دور پیشنهاد ارسال کرده است."
            )


        serializer.save()
class BidDetailView(
    generics.RetrieveAPIView
):

    permission_classes = [
        IsAuthenticated
    ]

    serializer_class = BidSerializer

    def get_queryset(self):

        return (
            Bid.objects
            .prefetch_related(
                "items",
                "payment_schedules",
            )
            .filter(
                workshop__members__user=self.request.user,
                workshop__members__status="active",
            )
            .distinct()
        )
class BidUpdateView(
    generics.UpdateAPIView
):

    queryset = Bid.objects.all()

    serializer_class = BidSerializer

    permission_classes = [
        IsAuthenticated
    ]

    http_method_names = [
        "patch"
    ]

    def perform_update(
        self,
        serializer
    ):

        bid = self.get_object()

        # ------------------------------------------
        # BID MUST STILL BE EDITABLE
        # ------------------------------------------

        participant_exists = (
            TenderParticipant.objects.filter(
                tender=bid.tender_round.tender,
                organization=bid.workshop,
            )
            .exists()
        )

        if not participant_exists:

            raise ValidationError(
                "این کارگاه در این مناقصه شرکت داده نشده است."
            )


        if bid.status != "draft":

            raise ValidationError(
                "این پیشنهاد دیگر قابل ویرایش نیست."
            )


        # ------------------------------------------
        # CURRENT USER MUST BELONG TO THIS WORKSHOP
        # ------------------------------------------

        membership_exists = (
            Membership.objects.filter(
                user=self.request.user,
                organization=bid.workshop,
                status="active",
            )
            .exists()
        )

        if not membership_exists:

            raise ValidationError(
                "شما عضو فعال این کارگاه نیستید."
            )


        serializer.save()

class BidDraftSaveView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        with transaction.atomic():
            bid = get_object_or_404(
                Bid.objects.select_for_update(),
                id=pk,
            )

            tender = bid.tender_round.tender

            # فقط صاحب همین پیشنهاد مجاز به ذخیره Draft است.
            membership_exists = Membership.objects.filter(
                user=request.user,
                organization=bid.workshop,
                status="active",
            ).exists()

            if not membership_exists:
                raise ValidationError(
                    "شما عضو فعال این کارگاه نیستید."
                )

            # کارگاه باید در مناقصه شرکت داده شده باشد.
            participant_exists = TenderParticipant.objects.filter(
                tender=tender,
                organization=bid.workshop,
            ).exists()

            if not participant_exists:
                raise ValidationError(
                    "این کارگاه در این مناقصه شرکت داده نشده است."
                )

            # فقط Draft قابل ذخیره مجدد است.
            if bid.status != "draft":
                raise ValidationError(
                    "این پیشنهاد دیگر قابل ذخیره به عنوان پیش‌نویس نیست."
                )

            # بعد از بسته‌شدن Round، Draft دیگر قابل ویرایش نیست.
            if bid.tender_round.status != "open":
                raise ValidationError(
                    "مهلت ارسال پیشنهاد به پایان رسیده است."
                )

            data = request.data

            # -------------------------------------------------
            # 1. اطلاعات اصلی Bid
            # -------------------------------------------------

            bid_fields = [
                "production_days",
                "delivery_days",
                "warranty_months",
                "technical_notes",
            ]

            for field in bid_fields:
                if field in data:
                    setattr(bid, field, data[field])

            if "discount_percentage" in data:
                discount_percentage = data["discount_percentage"]

                try:
                    discount_percentage = Decimal(
                        str(discount_percentage)
                    )
                except (InvalidOperation, TypeError, ValueError):
                    raise ValidationError({
                        "discount_percentage": "Invalid value."
                    })

                if discount_percentage < 0 or discount_percentage > 100:
                    raise ValidationError({
                        "discount_percentage": (
                            "Discount must be between 0 and 100."
                        )
                    })

                bid.discount_percentage = discount_percentage

            # -------------------------------------------------
            # 2. Bid Items
            # -------------------------------------------------

            items_data = data.get("items", [])

            if not isinstance(items_data, list):
                raise ValidationError({
                    "items": "Items must be a list."
                })

            project_item_ids = []

            for item_data in items_data:
                if not isinstance(item_data, dict):
                    raise ValidationError({
                        "items": "Each item must be an object."
                    })

                project_item_id = item_data.get("project_item")

                if not project_item_id:
                    raise ValidationError({
                        "items": "project_item is required."
                    })

                try:
                    project_item_id = int(project_item_id)
                except (TypeError, ValueError):
                    raise ValidationError({
                        "items": "Invalid project_item."
                    })

                project_item_ids.append(project_item_id)

            # جلوگیری از duplicate project_item در payload
            if len(project_item_ids) != len(set(project_item_ids)):
                raise ValidationError({
                    "items": "Duplicate project_item is not allowed."
                })

            # فقط ProjectItemهای همین Tender قابل ثبت هستند.
            valid_project_item_ids = set(
                tender.project.items.values_list(
                    "id",
                    flat=True,
                )
            )

            invalid_project_item_ids = [
                item_id
                for item_id in project_item_ids
                if item_id not in valid_project_item_ids
            ]

            if invalid_project_item_ids:
                raise ValidationError({
                    "items": (
                        "One or more project items do not belong "
                        "to this tender."
                    )
                })

            # Upsert
            existing_items = {
                item.project_item_id: item
                for item in bid.items.all()
            }

            for item_data in items_data:
                project_item_id = int(item_data["project_item"])

                quantity = item_data.get("quantity", 0)
                unit_price = item_data.get("unit_price", 0)

                try:
                    quantity = Decimal(str(quantity))
                    unit_price = Decimal(str(unit_price))
                except (InvalidOperation, TypeError, ValueError):
                    raise ValidationError({
                        "items": (
                            "Invalid quantity or unit_price."
                        )
                    })

                if quantity < 0:
                    raise ValidationError({
                        "items": "Quantity cannot be negative."
                    })

                if unit_price < 0:
                    raise ValidationError({
                        "items": "Unit price cannot be negative."
                    })

                item = existing_items.get(project_item_id)

                if item is None:
                    item = BidItem(
                        bid=bid,
                        project_item_id=project_item_id,
                    )

                item.quantity = quantity
                item.unit_price = unit_price
                item.availability = (
                    item_data.get("availability")
                    or "available"
                )
                item.technical_notes = (
                    item_data.get("technical_notes")
                    or ""
                )

                item.save()

            # حذف آیتم‌هایی که دیگر در Draft نیستند.
            bid.items.exclude(
                project_item_id__in=project_item_ids
            ).delete()

            # -------------------------------------------------
            # 3. Discount / Total
            # -------------------------------------------------

            # BidItem.save() مجموع قیمت آیتم‌ها را روی Bid
            # محاسبه می‌کند، اما برای حالتی که items خالی باشد
            # باید صریحاً total را صفر کنیم.
            if project_item_ids:
                bid.refresh_from_db(
                    fields=[
                        "total_amount",
                        "discount_amount",
                        "final_amount",
                    ]
                )
            else:
                bid.total_amount = Decimal("0")
                bid.calculate_final_amount()

            # -------------------------------------------------
            # 4. Payment Schedules
            # -------------------------------------------------

            payment_data = data.get("payment_schedules", [])

            if not isinstance(payment_data, list):
                raise ValidationError({
                    "payment_schedules": (
                        "Payment schedules must be a list."
                    )
                })

            stage_orders = []

            for stage_data in payment_data:
                if not isinstance(stage_data, dict):
                    raise ValidationError({
                        "payment_schedules": (
                            "Each payment schedule must be an object."
                        )
                    })

                stage_order = stage_data.get("stage_order")

                if stage_order is None:
                    raise ValidationError({
                        "payment_schedules": (
                            "stage_order is required."
                        )
                    })

                try:
                    stage_order = int(stage_order)
                except (TypeError, ValueError):
                    raise ValidationError({
                        "payment_schedules": (
                            "Invalid stage_order."
                        )
                    })

                if stage_order <= 0:
                    raise ValidationError({
                        "payment_schedules": (
                            "stage_order must be greater than zero."
                        )
                    })

                stage_orders.append(stage_order)

            if len(stage_orders) != len(set(stage_orders)):
                raise ValidationError({
                    "payment_schedules": (
                        "Duplicate stage_order is not allowed."
                    )
                })

            existing_schedules = {
                schedule.stage_order: schedule
                for schedule in bid.payment_schedules.all()
            }

            for stage_data in payment_data:
                stage_order = int(stage_data["stage_order"])

                percentage = stage_data.get("percentage", 0)

                try:
                    percentage = Decimal(str(percentage))
                except (InvalidOperation, TypeError, ValueError):
                    raise ValidationError({
                        "payment_schedules": (
                            "Invalid percentage."
                        )
                    })

                if percentage < 0:
                    raise ValidationError({
                        "payment_schedules": (
                            "Percentage cannot be negative."
                        )
                    })

                schedule = existing_schedules.get(stage_order)

                if schedule is None:
                    schedule = PaymentSchedule(
                        bid=bid,
                        stage_order=stage_order,
                    )

                schedule.title = (
                    stage_data.get("title")
                    or ""
                )
                schedule.percentage = percentage
                schedule.amount = (
                    bid.final_amount * percentage / Decimal("100")
                )
                schedule.description = (
                    stage_data.get("description")
                    or ""
                )

                schedule.save()

            # حذف Stageهایی که از Draft حذف شده‌اند.
            bid.payment_schedules.exclude(
                stage_order__in=stage_orders
            ).delete()

            # -------------------------------------------------
            # 5. ذخیره نهایی Bid
            # -------------------------------------------------

            bid.calculate_final_amount()

            bid.save(
                update_fields=[
                    "production_days",
                    "delivery_days",
                    "warranty_months",
                    "technical_notes",
                    "discount_percentage",
                    "discount_amount",
                    "final_amount",
                    "total_amount",
                    "updated_at",
                ]
            )


            # بعد از محاسبه نهایی، amount پرداخت‌ها را sync می‌کنیم.
            for schedule in bid.payment_schedules.all():
                schedule.amount = (
                    bid.final_amount *
                    schedule.percentage /
                    Decimal("100")
                )
                schedule.save(update_fields=["amount"])

            return Response({
                "status": "saved",
                "bid_id": bid.id,
                "bid_status": bid.status,
                "total_amount": bid.total_amount,
                "discount_percentage": bid.discount_percentage,
                "discount_amount": bid.discount_amount,
                "final_amount": bid.final_amount,
                "items_count": bid.items.count(),
                "payment_schedules_count": (
                    bid.payment_schedules.count()
                ),
            })
class BidSubmitView(APIView):

    permission_classes = [
        IsAuthenticated
    ]

    def post(self, request, pk):

        with transaction.atomic():

            bid = get_object_or_404(
                Bid.objects.select_for_update().select_related(
                    "tender_round__tender"
                ),
                id=pk,
            )

            # Active workshop membership check
            membership_exists = (
                Membership.objects
                .filter(
                    user=request.user,
                    organization=bid.workshop,
                    status="active",
                )
                .exists()
            )

            if not membership_exists:
                raise ValidationError(
                    "شما عضو فعال این کارگاه نیستید."
                )

            # Tender participation check
            participant_exists = (
                TenderParticipant.objects
                .filter(
                    tender=bid.tender_round.tender,
                    organization=bid.workshop,
                )
                .exists()
            )

            if not participant_exists:
                raise ValidationError(
                    "این کارگاه در این مناقصه شرکت داده نشده است."
                )

            if bid.status != "draft":
                raise ValidationError(
                    "این پیشنهاد قبلاً ارسال شده یا قابل ارسال نیست."
                )

            if bid.tender_round.status != "open":
                raise ValidationError(
                    "مهلت ارسال پیشنهاد به پایان رسیده است."
                )

            items = bid.items.all()

            if not items.exists():
                raise ValidationError(
                    "حداقل یک آیتم قیمت باید ثبت شود."
                )

            if not items.filter(total_price__gt=0).exists():
                raise ValidationError(
                    "جمع مبلغ پیشنهاد باید بیشتر از صفر باشد."
                )

            payment_schedules = bid.payment_schedules.all()

            if not payment_schedules.exists():
                raise ValidationError(
                    "برای ارسال پیشنهاد، مراحل پرداخت را تعریف کنید."
                )

            if any(
                Decimal(str(schedule.percentage)) <= Decimal("0")
                for schedule in payment_schedules
            ):
                raise ValidationError(
                    "درصد هر مرحله پرداخت باید بیشتر از صفر باشد."
                )

            total_percentage = sum(
                (
                    Decimal(str(schedule.percentage))
                    for schedule in payment_schedules
                ),
                Decimal("0.00"),
            )

            if total_percentage != Decimal("100.00"):
                raise ValidationError(
                    "مجموع درصد مراحل پرداخت باید دقیقاً ۱۰۰٪ باشد."
                )

            # Allocate a stable alias before submission.
            # The alias and submitted status share the outer transaction.
            assign_bid_alias(bid)

            bid.status = "submitted"

            bid.save(
                update_fields=[
                    "status",
                    "updated_at",
                ]
            )

        return Response(
            {
                "status": "ok",
                "bid_id": bid.id,
                "bid_status": bid.status,
                "public_alias": bid.public_alias,
            }
        )


class BidDiscountUpdateView(
    generics.GenericAPIView
):

    queryset = Bid.objects.all()

    permission_classes = [
        IsAuthenticated
    ]

    def patch(
        self,
        request,
        pk
    ):

        bid = get_object_or_404(
            Bid,
            id=pk
        )


        membership_exists = (
            Membership.objects.filter(
                user=request.user,
                organization=bid.workshop,
                status="active",
            )
            .exists()
        )

        if not membership_exists:

            raise ValidationError(
                "شما عضو فعال این کارگاه نیستید."
            )


        if bid.status != "draft":

            raise ValidationError(
                "این پیشنهاد دیگر قابل ویرایش نیست."
            )


        discount_percentage = request.data.get(
            "discount_percentage"
        )


        if discount_percentage is None:

            raise ValidationError(
                {
                    "discount_percentage":
                    "Discount percentage is required."
                }
            )


        try:

            discount_percentage = Decimal(
                str(discount_percentage)
            )

        except (InvalidOperation, TypeError):

            raise ValidationError(
                {
                     "discount_percentage":
                     "Invalid value."
                }
            )

            raise ValidationError(
                {
                    "discount_percentage":
                    "Invalid value."
                }
            )


        if discount_percentage < 0 or discount_percentage > 100:

            raise ValidationError(
                {
                    "discount_percentage":
                    "Discount must be between 0 and 100."
                }
            )


        bid.discount_percentage = (
            discount_percentage
        )


        bid.calculate_final_amount()

        bid.save(
            update_fields=[
                "discount_amount",
                "final_amount",
            ]
        )


        return Response(
            {
                "bid_id": bid.id,
                "total_amount": bid.total_amount,
                "discount_percentage": bid.discount_percentage,
                "discount_amount": bid.discount_amount,
                "final_amount": bid.final_amount,
            }
        )
class BidItemCreateView(
    generics.CreateAPIView
):

    queryset = BidItem.objects.all()

    serializer_class = BidItemSerializer

    permission_classes = [
        IsAuthenticated
    ]


    def perform_create(self, serializer):

        bid_id = self.kwargs["bid_id"]

        bid = Bid.objects.get(
            id=bid_id
        )


        if bid.status != "draft":

            raise ValidationError(
                "این پیشنهاد دیگر قابل ویرایش نیست."
            )


        membership_exists = (
            Membership.objects.filter(
                user=self.request.user,
                organization=bid.workshop,
                status="active",
            )
            .exists()
        )

        if not membership_exists:

            raise ValidationError(
                "شما عضو فعال این کارگاه نیستید."
            )


        serializer.save(
            bid=bid
        )
class TenderEvaluationView(generics.GenericAPIView):

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):

        tender = get_object_or_404(Tender, pk=pk)

        if not has_consultant_tender_access(request.user, tender):
            return Response(
                {"status": "forbidden", "message": "دسترسی ارزیابی فقط برای مشاور مجاز است."},
                status=403,
            )

        if not tender_is_revealed(tender):
            return Response(
                {"status": "locked", "message": "ابتدا باید بازگشایی پیشنهادها ثبت شود."},
                status=403,
            )

        return Response(evaluate_tender(tender.id))


class TenderReportView(generics.GenericAPIView):

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):

        tender = get_object_or_404(Tender, pk=pk)

        allowed = (
            has_consultant_tender_access(request.user, tender)
            or has_customer_tender_access(request.user, tender)
        )

        if not allowed:
            return Response(
                {"status": "forbidden", "message": "شما مجاز به مشاهده این گزارش نیستید."},
                status=403,
            )

        if not (
            tender.commission_check_1
            and tender.commission_check_2
            and tender.rankings_published_at
        ):
            return Response(
                {
                    "status": "locked",
                    "message": "گزارش پس از تأیید هر دو کارمزد و انتشار رتبه‌بندی در دسترس قرار می‌گیرد.",
                },
                status=403,
            )

        return Response(build_tender_report(tender.id))


class PaymentScheduleListCreateView(generics.ListCreateAPIView):

    serializer_class = PaymentScheduleSerializer

    permission_classes = [
        IsAuthenticated
    ]

    def get_bid(self):

        bid_id = self.kwargs.get("bid_id")

        return get_object_or_404(
            Bid,
            id=bid_id,
        )


    def get_queryset(self):

        bid = self.get_bid()

        membership_exists = (
            Membership.objects.filter(
                user=self.request.user,
                organization=bid.workshop,
                status="active",
            )
            .exists()
        )

        if not membership_exists:

            return PaymentSchedule.objects.none()

        return PaymentSchedule.objects.filter(
            bid=bid
        )


    def perform_create(self, serializer):

        bid_id = self.kwargs.get("bid_id")

        bid = Bid.objects.get(
            id=bid_id
        )

        last_stage = bid.payment_schedules.order_by(
            "-stage_order"
        ).first()

        next_stage = 1

        if last_stage:
            next_stage = last_stage.stage_order + 1

        percentage = serializer.validated_data["percentage"]

        amount = (
            bid.final_amount * percentage / 100
        )

        serializer.save(
            bid=bid,
            stage_order=next_stage,
            amount=amount,
        )
class ConsultantBidReviewView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        with transaction.atomic():
            bid = get_object_or_404(
                Bid.objects.select_for_update().select_related(
                    "tender_round__tender"
                ),
                pk=pk,
            )
            tender = bid.tender_round.tender

            if not has_consultant_tender_access(request.user, tender):
                raise PermissionDenied("Consultant access required.")

            if tender.status != "closed" or tender.revealed_at is not None:
                raise ValidationError(
                    "Review is available only after closure and before reveal."
                )

            if bid.status != "submitted":
                raise ValidationError(
                    "Only submitted bids can be reviewed."
                )

            decision = request.data.get("decision")
            if decision not in ("approved", "rejected"):
                raise ValidationError({
                    "decision": "Use 'approved' or 'rejected'."
                })

            reason = str(
                request.data.get("rejection_reason", "")
            ).strip()

            if decision == "rejected" and not reason:
                raise ValidationError({
                    "rejection_reason": "A rejection reason is required."
                })

            bid.review_status = decision
            bid.reviewed_at = timezone.now()
            bid.reviewed_by = request.user
            bid.rejection_reason = reason if decision == "rejected" else ""
            bid.save(update_fields=[
                "review_status",
                "reviewed_at",
                "reviewed_by",
                "rejection_reason",
            ])

        return Response({
            "id": bid.id,
            "public_alias": bid.public_alias,
            "review_status": bid.review_status,
            "reviewed_at": bid.reviewed_at,
            "rejection_reason": bid.rejection_reason,
        })


class TenderPreRevealApprovalView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        with transaction.atomic():
            tender = get_object_or_404(
                Tender.objects.select_for_update(),
                pk=pk,
            )

            if not has_consultant_tender_access(
                request.user,
                tender,
            ):
                raise PermissionDenied(
                    "Consultant access required."
                )

            if (
                tender.status != "closed"
                or tender.revealed_at is not None
            ):
                raise ValidationError(
                    "Only a closed, unrevealed tender can be approved."
                )

            if tender.pre_reveal_approved_at is not None:
                return Response({
                    "tender_id": tender.id,
                    "status": tender.status,
                    "pre_reveal_approved_at": (
                        tender.pre_reveal_approved_at
                    ),
                })

            active_round = (
                tender.rounds
                .filter(status="closed")
                .order_by("-round_number")
                .first()
            )

            if active_round is None:
                raise ValidationError(
                    "No closed tender round is available."
                )

            submitted_bids = Bid.objects.filter(
                tender_round=active_round,
                status="submitted",
            )

            if submitted_bids.filter(
                review_status="pending",
            ).exists():
                raise ValidationError(
                    "All submitted bids must be reviewed first."
                )

            if not submitted_bids.filter(
                review_status="approved",
            ).exists():
                raise ValidationError(
                    "At least one technically approved bid is required."
                )

            tender.pre_reveal_approved_at = timezone.now()
            tender.save(update_fields=[
                "pre_reveal_approved_at",
                "updated_at",
            ])

        return Response({
            "tender_id": tender.id,
            "status": tender.status,
            "pre_reveal_approved_at": (
                tender.pre_reveal_approved_at
            ),
        })

class TenderRejectView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        reason = str(request.data.get("reason", "")).strip()
        if not reason:
            raise ValidationError({
                "reason": "A cancellation reason is required."
            })

        with transaction.atomic():
            tender = get_object_or_404(
                Tender.objects.select_for_update(),
                pk=pk,
            )

            if not has_consultant_tender_access(request.user, tender):
                raise PermissionDenied("Consultant access required.")

            if tender.status == "cancelled":
                return Response({
                    "tender_id": tender.id,
                    "status": tender.status,
                    "cancellation_reason": tender.cancellation_reason,
                })

            if tender.status not in ("draft", "open", "closed"):
                raise ValidationError(
                    "Only a tender that has not been revealed can be cancelled."
                )

            if tender.status == "closed":
                active_round = (
                    tender.rounds
                    .filter(status="closed")
                    .order_by("-round_number")
                    .first()
                )

                if active_round is None:
                    raise ValidationError(
                        "No closed tender round is available."
                    )

                pending_bids_exist = Bid.objects.filter(
                    tender_round=active_round,
                    status="submitted",
                    review_status="pending",
                ).exists()

                if pending_bids_exist:
                    raise ValidationError(
                        "All submitted bids must be reviewed before cancellation."
                    )
            tender.status = "cancelled"
            tender.cancellation_reason = reason
            tender.save(update_fields=[
                "status",
                "cancellation_reason",
                "updated_at",
            ])

        return Response({
            "tender_id": tender.id,
            "status": tender.status,
            "cancellation_reason": tender.cancellation_reason,
        })


class TenderPreliminaryApprovalView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        with transaction.atomic():
            tender = get_object_or_404(
                Tender.objects.select_for_update(),
                pk=pk,
            )

            if not has_consultant_tender_access(request.user, tender):
                raise PermissionDenied("Consultant access required.")

            if tender.status != "revealed" or tender.revealed_at is None:
                raise ValidationError(
                    "Tender must be revealed before preliminary approval."
                )

            if tender.preliminary_approved_at is not None:
                return Response({
                    "tender_id": tender.id,
                    "status": tender.status,
                    "preliminary_approved_at": tender.preliminary_approved_at,
                })

            latest_round = (
                tender.rounds
                .filter(status="evaluated")
                .order_by("-round_number")
                .first()
            )
            if latest_round is None:
                raise ValidationError(
                    "No evaluated tender round available for approval."
                )

            pending_exists = Bid.objects.filter(
                tender_round=latest_round,
                status="submitted",
                review_status="pending",
            ).exists()

            if pending_exists:
                raise ValidationError(
                    "All submitted bids must be reviewed before approval."
                )

            eligible_exists = Bid.objects.filter(
                tender_round=latest_round,
                status="submitted",
                review_status="approved",
            ).exists()

            if not eligible_exists:
                raise ValidationError(
                    "No eligible bids remain for approval."
                )

            tender.preliminary_approved_at = timezone.now()
            tender.save(update_fields=[
                "preliminary_approved_at",
                "updated_at",
            ])

        return Response({
            "tender_id": tender.id,
            "status": tender.status,
            "preliminary_approved_at": tender.preliminary_approved_at,
        })


class TenderRevealView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        tender = get_object_or_404(Tender, pk=pk)

        if not has_consultant_tender_access(request.user, tender):
            raise PermissionDenied("Consultant access required.")

        consultant_membership = (
            Membership.objects
            .filter(
                user=request.user,
                status="active",
                role_fk__name="consultant",
                project_assignments__project=tender.project,
                project_assignments__status="active",
            )
            .select_related("organization", "role_fk")
            .first()
        )

        try:
            tender = reveal_tender(
                tender.id,
                actor=request.user,
                membership=consultant_membership,
            )
        except ValueError as exc:
            raise ValidationError({"error": str(exc)})

        return Response({
            "tender_id": tender.id,
            "status": tender.status,
            "revealed_at": tender.revealed_at,
            "preliminary_approved_at": tender.preliminary_approved_at,
        })


class TenderCommissionCheckView(APIView):
    permission_classes = [IsAuthenticated]
    check_number = None

    def post(self, request, pk):
        check_number = self.check_number

        if check_number not in (1, 2):
            raise ValidationError({"check_number": "Invalid commission check."})

        with transaction.atomic():
            tender = get_object_or_404(
                Tender.objects.select_for_update(),
                pk=pk,
            )

            if not has_consultant_tender_access(request.user, tender):
                raise PermissionDenied("Consultant access required.")

            if tender.status != "revealed" or not tender.preliminary_approved_at:
                raise ValidationError(
                    "Tender must be revealed before commission checks."
                )

            if tender.rankings_published_at is not None:
                raise ValidationError(
                    "Commission checks cannot be changed after rankings are published."
                )

            field_name = f"commission_check_{check_number}"

            if not getattr(tender, field_name):
                setattr(tender, field_name, True)
                tender.save(update_fields=[field_name])

        return Response({
            "tender_id": tender.id,
            "commission_check_1": tender.commission_check_1,
            "commission_check_2": tender.commission_check_2,
            "rankings_published_at": tender.rankings_published_at,
        })


class TenderPublishRankingsView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        with transaction.atomic():
            tender = get_object_or_404(
                Tender.objects.select_for_update(),
                pk=pk,
            )

            if not has_consultant_tender_access(request.user, tender):
                raise PermissionDenied("Consultant access required.")

            if tender.status != "revealed" or not tender.preliminary_approved_at:
                raise ValidationError(
                    "Tender must be revealed before publishing rankings."
                )

            if not (
                tender.commission_check_1
                and tender.commission_check_2
            ):
                raise ValidationError(
                    "Both commission checks must be completed before publishing rankings."
                )

            if tender.rankings_published_at is None:
                tender.rankings_published_at = timezone.now()
                tender.save(update_fields=["rankings_published_at"])

        return Response({
            "tender_id": tender.id,
            "commission_check_1": tender.commission_check_1,
            "commission_check_2": tender.commission_check_2,
            "rankings_published_at": tender.rankings_published_at,
        })


class TenderBidListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = BidSerializer

    def _get_tender(self):
        if not hasattr(self, "_visible_tender"):
            self._visible_tender = get_object_or_404(
                Tender,
                id=self.kwargs.get("tender_id"),
            )
        return self._visible_tender

    def _get_viewer_type(self):
        viewer_type = self.request.query_params.get("viewer_type")
        if viewer_type not in ("consultant", "customer", "workshop"):
            raise PermissionDenied("Invalid tender viewer role.")
        return viewer_type

    def _get_evaluation_by_bid_id(self, tender):
        if not hasattr(self, "_evaluation_by_bid_id"):
            evaluation = evaluate_tender(tender.id)
            self._evaluation_by_bid_id = {
                item["bid_id"]: item
                for item in evaluation.get("results", [])
                if item.get("bid_id") is not None
            }
        return self._evaluation_by_bid_id

    def get_queryset(self):
        from .visibility import (
            get_visible_bids,
            tender_is_revealed,
            tender_rankings_are_published,
        )

        tender = self._get_tender()
        viewer_type = self._get_viewer_type()
        user = self.request.user

        if viewer_type == "consultant":
            if not has_consultant_tender_access(user, tender):
                raise PermissionDenied("Consultant access required.")
            return get_visible_bids(tender, "consultant")

        if viewer_type == "customer":
            if not has_customer_tender_access(user, tender):
                raise PermissionDenied("Customer access required.")

            bids = get_visible_bids(tender, "customer")

            if tender_rankings_are_published(tender):
                return bids


            return bids

        if viewer_type == "workshop":
            if not has_workshop_tender_access(user, tender):
                raise PermissionDenied("Workshop access required.")

            participant_organization_ids = TenderParticipant.objects.filter(
                tender=tender,
            ).values_list("organization_id", flat=True)

            active_organization_ids = Membership.objects.filter(
                user=user,
                status="active",
                organization_id__in=participant_organization_ids,
            ).values_list("organization_id", flat=True)

            return Bid.objects.filter(
                tender_round__tender=tender,
                workshop_id__in=active_organization_ids,
            ).distinct()

        raise PermissionDenied("Access denied.")

    def get_serializer_class(self):
        from .visibility import (
            tender_is_revealed,
            tender_rankings_are_published,
        )

        viewer_type = self._get_viewer_type()
        tender = self._get_tender()

        if viewer_type == "customer":
            if tender_rankings_are_published(tender):
                return CustomerRankedBidSerializer

            if tender.preliminary_approved_at:
                return CustomerPriceBidSerializer

            return AnonymousBidSerializer

        if viewer_type == "consultant" and not tender_is_revealed(tender):
            return ConsultantBidReviewSerializer

        return BidSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        tender = self._get_tender()

        from .visibility import tender_rankings_are_published

        if (
            self._get_viewer_type() == "customer"
            and tender_rankings_are_published(tender)
        ):
            context["evaluation_by_bid_id"] = (
                self._get_evaluation_by_bid_id(tender)
            )

        return context


class AnonymousTenderBidListView(
    generics.ListAPIView
):

    permission_classes = [IsAuthenticated]

    serializer_class = AnonymousBidSerializer

    def get_queryset(self):

        tender_id = self.kwargs.get(
            "tender_id"
        )

        tender = get_object_or_404(
            Tender,
            id=tender_id,
        )

        if not (
            has_customer_tender_access(self.request.user, tender)
            or has_consultant_tender_access(self.request.user, tender)
        ):
            raise NotFound("Tender not found.")

        if tender.status != "revealed":
            return Bid.objects.none()

        active_round = (
            tender.rounds
            .filter(
                status__in=[
                    "evaluated",
                    "closed",
                ]
            )
            .order_by(
                "-round_number"
            )
            .first()
        )

        if not active_round:
            return Bid.objects.none()

        return (
            Bid.objects
            .filter(
                tender_round=active_round,
                status="submitted",
            )
            .order_by(
                "id"
            )
        )
class TenderSelectBidView(
    generics.GenericAPIView
):

    queryset = Tender.objects.all()

    serializer_class = TenderSelectBidSerializer

    def post(
        self,
        request,
        tender_id
    ):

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
                tender_id=tender_id,
                bid_id=bid_id,
                user=request.user,
            )

        except ValueError as e:

            return Response(
                {
                    "error": str(e)
                },
                status=400
            )

        return Response(
            {
                "message":
                    "Tender bid selected successfully.",

                "selection_id":
                    selection.id,

                "tender_id":
                    selection.tender_id,

                "bid_id":
                    selection.bid_id,

                "status":
                    selection.status,

                "selected_workshop":
                    (
                        selection.bid.workshop.name
                        if selection.bid.workshop
                        else None
                    ),

                "selected_by":
                    selection.selected_by_id,

                "selected_at":
                    selection.selected_at,
            },
            status=201
        )


class TenderSelectionLockView(APIView):
    """
    Lock or unlock the customer's current selection.
    This action does not award the tender.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        locked = request.data.get("locked")

        if not isinstance(locked, bool):
            raise ValidationError({
                "locked": "This field must be true or false."
            })

        with transaction.atomic():
            tender = get_object_or_404(
                Tender.objects.select_for_update(),
                pk=pk,
            )

            if not has_consultant_tender_access(
                request.user,
                tender,
            ):
                raise PermissionDenied(
                    "Consultant access required."
                )

            selection = (
                CustomerTenderSelection.objects
                .select_for_update()
                .filter(tender=tender)
                .select_related("bid", "bid__workshop")
                .first()
            )

            if selection is None:
                raise ValidationError({
                    "selection": (
                        "The customer has not selected a bid yet."
                    )
                })

            if TenderAward.objects.filter(tender=tender).exists():
                raise ValidationError({
                    "selection": (
                        "The tender already has a final award."
                    )
                })

            selection.is_locked = locked
            selection.save(
                update_fields=["is_locked", "updated_at"]
            )

        return Response({
            "selection_id": selection.id,
            "tender_id": tender.id,
            "bid_id": selection.bid_id,
            "is_locked": selection.is_locked,
            "message": (
                "Customer selection locked."
                if selection.is_locked
                else "Customer selection unlocked."
            ),
        }, status=200)

class TenderAwardView(
    generics.GenericAPIView
):

    queryset = Tender.objects.all()

    serializer_class = TenderAwardCreateSerializer


    def post(self, request, pk):

        serializer = self.get_serializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        bid_id = serializer.validated_data["bid_id"]


        try:

            award = award_tender(
                tender_id=pk,
                bid_id=bid_id,
                user=request.user,
            )

        except ValueError as e:

            return Response(
                {
                    "error": str(e)
                },
                status=400
            )


        return Response(
            TenderAwardSerializer(award).data,
            status=201
        )
