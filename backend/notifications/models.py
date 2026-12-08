from django.conf import settings
from django.db import models


class Notification(models.Model):
    title = models.CharField(max_length=160)
    message = models.TextField()
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_notifications",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class NotificationRecipient(models.Model):
    notification = models.ForeignKey(
        Notification,
        on_delete=models.CASCADE,
        related_name="recipients",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_notifications",
    )
    membership = models.ForeignKey(
        "organizations.Membership",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notification_recipients",
    )
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-notification__created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["notification", "membership"],
                name="unique_notif_membership",
            )
        ]
        indexes = [
            models.Index(fields=["user", "read_at"]),
            models.Index(
                fields=["membership", "read_at"],
                name="notif_mem_read_idx",
            ),
        ]

    def __str__(self):
        return "{} - {}".format(
            self.membership_id or self.user_id,
            self.notification_id,
        )
