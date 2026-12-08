from django.urls import path

from .views import (
    NotificationListAPIView,
    NotificationMarkAllReadAPIView,
    NotificationMarkReadAPIView,
)

app_name = "notifications"

urlpatterns = [
    path("", NotificationListAPIView.as_view(), name="list"),
    path("read-all/", NotificationMarkAllReadAPIView.as_view(), name="read_all"),
    path("<int:recipient_id>/read/", NotificationMarkReadAPIView.as_view(), name="mark_read"),
]
