from django.db import models
from django.db.models import Q


class StatusProbeResult(models.Model):
    STATUS_OPERATIONAL = "operational"
    STATUS_DEGRADED = "degraded"
    STATUS_DOWN = "down"
    STATUS_UNKNOWN = "unknown"

    STATUS_CHOICES = [
        (STATUS_OPERATIONAL, "Operational"),
        (STATUS_DEGRADED, "Degraded"),
        (STATUS_DOWN, "Down"),
        (STATUS_UNKNOWN, "Unknown"),
    ]

    service_key = models.CharField(max_length=64)
    service_name = models.CharField(max_length=100)
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_UNKNOWN,
    )
    latency_ms = models.PositiveIntegerField(
        null=True,
        blank=True,
    )
    message = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )
    checked_at = models.DateTimeField(auto_now_add=True)
    metadata = models.JSONField(
        default=dict,
        blank=True,
    )

    class Meta:
        ordering = ["-checked_at"]
        indexes = [
            models.Index(
                fields=["service_key", "-checked_at"],
                name="home_probe_service_time_idx",
            ),
            models.Index(
                fields=["status", "-checked_at"],
                name="home_probe_status_time_idx",
            ),
        ]

    def __str__(self):
        return "{}: {}".format(self.service_key, self.status)


class StatusIncident(models.Model):
    SEVERITY_WARNING = "warning"
    SEVERITY_CRITICAL = "critical"

    SEVERITY_CHOICES = [
        (SEVERITY_WARNING, "Warning"),
        (SEVERITY_CRITICAL, "Critical"),
    ]

    service_key = models.CharField(max_length=64)
    service_name = models.CharField(max_length=100)
    severity = models.CharField(
        max_length=16,
        choices=SEVERITY_CHOICES,
        default=SEVERITY_CRITICAL,
    )
    title = models.CharField(max_length=180)
    details = models.TextField(blank=True, default="")
    started_at = models.DateTimeField()
    last_seen_at = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True, blank=True)
    occurrences = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [
            models.Index(
                fields=["-started_at"],
                name="home_incident_started_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["service_key"],
                condition=Q(resolved_at__isnull=True),
                name="home_one_open_incident_per_service",
            ),
        ]

    def __str__(self):
        return "{}: {}".format(self.service_key, self.title)
