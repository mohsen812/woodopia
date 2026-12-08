from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from workspace.services import get_active_membership

from .models import NotificationRecipient


def _get_notification_membership(request):
    """
    Return the active workspace membership for this request.
    Notifications are unavailable without an active membership
    in an active organization.
    """
    membership = get_active_membership(request)

    if (
        membership is None
        or membership.organization.status != "active"
        or not request.user.is_active
    ):
        raise PermissionDenied("An active workspace is required.")

    return membership


class NotificationListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        membership = _get_notification_membership(request)

        recipients = (
            NotificationRecipient.objects
            .filter(
                user=request.user,
                membership=membership,
            )
            .select_related("notification", "notification__sender")
            .order_by("-notification__created_at")
        )

        unread_count = recipients.filter(read_at__isnull=True).count()
        items = []

        for recipient in recipients[:50]:
            notification = recipient.notification
            sender = notification.sender

            items.append({
                "id": recipient.id,
                "title": notification.title,
                "message": notification.message,
                "sender": (
                    sender.get_full_name() or sender.email
                    if sender else ""
                ),
                "created_at": notification.created_at.isoformat(),
                "read_at": (
                    recipient.read_at.isoformat()
                    if recipient.read_at else None
                ),
                "is_read": recipient.read_at is not None,
            })

        return Response({
            "unread_count": unread_count,
            "results": items,
        })


class NotificationMarkReadAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, recipient_id):
        membership = _get_notification_membership(request)

        recipient = get_object_or_404(
            NotificationRecipient,
            pk=recipient_id,
            user=request.user,
            membership=membership,
        )

        if recipient.read_at is None:
            recipient.read_at = timezone.now()
            recipient.save(update_fields=["read_at"])

        return Response({
            "success": True,
            "id": recipient.id,
            "is_read": True,
            "read_at": recipient.read_at.isoformat(),
        })


class NotificationMarkAllReadAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        membership = _get_notification_membership(request)

        updated_count = NotificationRecipient.objects.filter(
            user=request.user,
            membership=membership,
            read_at__isnull=True,
        ).update(read_at=timezone.now())

        return Response({
            "success": True,
            "updated_count": updated_count,
        })
