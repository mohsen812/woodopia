import asyncio
import logging
import time
import uuid

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.utils import timezone

from home.models import StatusIncident, StatusProbeResult
from users.models import User
from organizations.models import Membership, Organization
from projects.models import Project
from tenders.models import Tender
from chat.models import Conversation, Message
from notifications.models import Notification, NotificationRecipient


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run one FEENET system status monitoring cycle."

    def add_arguments(self, parser):
        parser.add_argument(
            "--min-interval",
            type=int,
            default=0,
            help="Minimum seconds between monitoring cycles.",
        )

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            self.stderr.write("Status monitoring requires PostgreSQL.")
            return "STATUS_CHECK_UNSUPPORTED"

        lock_id = 824731946210

        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [lock_id])
            locked = cursor.fetchone()[0]

        if not locked:
            self.stdout.write("A status monitoring cycle is already running.")
            return "STATUS_CHECK_SKIPPED_LOCKED"

        try:
            min_interval = max(0, int(options.get("min_interval", 0) or 0))

            if min_interval:
                latest = StatusProbeResult.objects.order_by("-checked_at").first()
                if latest and latest.checked_at:
                    elapsed = (timezone.now() - latest.checked_at).total_seconds()
                    if elapsed < min_interval:
                        self.stdout.write("A recent status monitoring cycle already exists.")
                        return "STATUS_CHECK_SKIPPED_COOLDOWN"

            return self._run_probes(*args, **options)

        finally:
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_unlock(%s)", [lock_id])
            except Exception:
                logger.exception("Could not release status monitoring advisory lock")

    def _run_probes(self, *args, **options):
        probes = [
            ("database", "پایگاه داده", self.check_database),
            ("authentication", "احراز هویت", self.check_authentication),
            ("customer_panel", "پنل مشتری", self.check_customer_panel),
            ("designer_panel", "پنل طراح", self.check_designer_panel),
            ("workshop_panel", "پنل کارگاه", self.check_workshop_panel),
            ("consultant_panel", "پنل مشاور", self.check_consultant_panel),
            ("projects", "مدیریت پروژه‌ها", self.check_projects),
            ("tenders", "مناقصه‌ها", self.check_tenders),
            ("chat", "گفت‌وگو و پیام‌ها", self.check_chat),
            ("notifications", "اعلان‌ها", self.check_notifications),
            ("file_storage", "ذخیره‌سازی فایل", self.check_file_storage),
            ("channel_layer", "لایه ارتباطی داخلی", self.check_channel_layer),
        ]

        self.stdout.write("FEENET status monitoring started.")

        for service_key, service_name, probe in probes:
            started = time.monotonic()
            status = StatusProbeResult.STATUS_OPERATIONAL
            message = "بررسی با موفقیت انجام شد."
            metadata = {}

            try:
                probe()
            except Exception:
                status = StatusProbeResult.STATUS_DOWN
                message = "در بررسی این سرویس اختلال رخ داده است."
                logger.exception(
                    "Status probe failed: %s",
                    service_key,
                )

            latency_ms = int(
                (time.monotonic() - started) * 1000
            )

            try:
                self.record_result(
                    service_key=service_key,
                    service_name=service_name,
                    status=status,
                    latency_ms=latency_ms,
                    message=message,
                    metadata=metadata,
                )
            except Exception:
                logger.exception(
                    "Could not save status result: %s",
                    service_key,
                )
                self.stderr.write(
                    self.style.ERROR(
                        "{}: result could not be saved".format(
                            service_key
                        )
                    )
                )
                continue

            label = (
                "OPERATIONAL"
                if status == StatusProbeResult.STATUS_OPERATIONAL
                else "DOWN"
            )
            output = "{} | {} ms".format(label, latency_ms)

            if status == StatusProbeResult.STATUS_OPERATIONAL:
                self.stdout.write(
                    self.style.SUCCESS(
                        "{}: {}".format(service_key, output)
                    )
                )
            else:
                self.stderr.write(
                    self.style.ERROR(
                        "{}: {}".format(service_key, output)
                    )
                )

        self.stdout.write(
            self.style.SUCCESS(
                "FEENET status monitoring cycle finished."
            )
        )

    def record_result(
        self,
        service_key,
        service_name,
        status,
        latency_ms,
        message,
        metadata,
    ):
        now = timezone.now()

        with transaction.atomic():
            StatusProbeResult.objects.create(
                service_key=service_key,
                service_name=service_name,
                status=status,
                latency_ms=latency_ms,
                message=message,
                metadata=metadata,
            )

            incident = (
                StatusIncident.objects.select_for_update()
                .filter(
                    service_key=service_key,
                    resolved_at__isnull=True,
                )
                .first()
            )

            if status == StatusProbeResult.STATUS_OPERATIONAL:
                if incident:
                    incident.resolved_at = now
                    incident.last_seen_at = now
                    incident.save(
                        update_fields=[
                            "resolved_at",
                            "last_seen_at",
                            "updated_at",
                        ]
                    )
                return

            if incident:
                incident.last_seen_at = now
                incident.occurrences += 1
                incident.severity = StatusIncident.SEVERITY_CRITICAL
                incident.save(
                    update_fields=[
                        "last_seen_at",
                        "occurrences",
                        "severity",
                        "updated_at",
                    ]
                )
            else:
                StatusIncident.objects.create(
                    service_key=service_key,
                    service_name=service_name,
                    severity=StatusIncident.SEVERITY_CRITICAL,
                    title="اختلال در {}".format(service_name),
                    details=message,
                    started_at=now,
                    last_seen_at=now,
                )

    @staticmethod
    def check_database():
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            if cursor.fetchone()[0] != 1:
                raise RuntimeError("Database health query failed.")

    @staticmethod
    def check_authentication():
        list(User.objects.values_list("pk", flat=True)[:1])

    @staticmethod
    def check_customer_panel():
        list(
            Membership.objects.filter(
                organization__organization_type="customer",
                status="active",
            ).values_list("pk", flat=True)[:1]
        )

    @staticmethod
    def check_designer_panel():
        list(
            Membership.objects.filter(
                organization__organization_type="designer",
                status="active",
            ).values_list("pk", flat=True)[:1]
        )

    @staticmethod
    def check_workshop_panel():
        list(
            Membership.objects.filter(
                organization__organization_type="workshop",
                status="active",
            ).values_list("pk", flat=True)[:1]
        )

    @staticmethod
    def check_consultant_panel():
        list(
            Membership.objects.filter(
                organization__organization_type="company",
                role_fk__name="consultant",
                status="active",
            ).values_list("pk", flat=True)[:1]
        )

    @staticmethod
    def check_projects():
        list(Project.objects.values_list("pk", flat=True)[:1])

    @staticmethod
    def check_tenders():
        list(Tender.objects.values_list("pk", flat=True)[:1])

    @staticmethod
    def check_chat():
        list(Conversation.objects.values_list("pk", flat=True)[:1])
        list(Message.objects.values_list("pk", flat=True)[:1])

    @staticmethod
    def check_notifications():
        list(Notification.objects.values_list("pk", flat=True)[:1])
        list(
            NotificationRecipient.objects.values_list("pk", flat=True)[:1]
        )

    @staticmethod
    def check_file_storage():
        name = "status-probes/{}.txt".format(uuid.uuid4().hex)
        payload = b"FEENET status storage probe"

        saved_name = None

        try:
            saved_name = default_storage.save(
                name,
                ContentFile(payload),
            )

            with default_storage.open(saved_name, "rb") as stored_file:
                if stored_file.read() != payload:
                    raise RuntimeError("Storage read verification failed.")
        finally:
            if saved_name:
                default_storage.delete(saved_name)

    @staticmethod
    def check_channel_layer():
        channel_layer = get_channel_layer()

        if channel_layer is None:
            raise RuntimeError("Channel layer is not configured.")

        async def round_trip():
            channel_name = await channel_layer.new_channel(
                "feenet_status_probe"
            )
            group_name = "feenet_status_{}".format(uuid.uuid4().hex)

            try:
                await channel_layer.group_add(
                    group_name,
                    channel_name,
                )
                await channel_layer.group_send(
                    group_name,
                    {
                        "type": "status.ping",
                        "probe": "feenet",
                    },
                )
                event = await asyncio.wait_for(
                    channel_layer.receive(channel_name),
                    timeout=3,
                )

                if event.get("probe") != "feenet":
                    raise RuntimeError(
                        "Channel layer round-trip verification failed."
                    )
            finally:
                await channel_layer.group_discard(
                    group_name,
                    channel_name,
                )

        async_to_sync(round_trip)()
