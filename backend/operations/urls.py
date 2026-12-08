from django.urls import path

from notifications.operations_views import operations_notifications

from .views import (
    api_online_users,
    change_workshop_status,
    change_workshop_tender_availability,
    operations_account,
    operations_dashboard,
    operations_access_requests,
    operations_organization_requests,
    operations_projects,
    operations_workshops,
    operations_activity,
    reassign_consultant,
    reassign_designer,
    review_access_request,
    user_detail,
    access_request_detail,
)


app_name = "operations"

urlpatterns = [
    path("api/online-users/", api_online_users, name="api_online_users"),
    path("", operations_dashboard, name="dashboard"),
    path("notifications/", operations_notifications, name="notifications"),
    path("access-requests/", operations_access_requests, name="access_requests"),
    path("organization-requests/", operations_organization_requests, name="organization_requests"),
    path("projects/", operations_projects, name="projects"),
    path("workshops/", operations_workshops, name="workshops"),
    path("activity/", operations_activity, name="activity"),
    path(
        "projects/<int:project_id>/consultant/reassign/",
        reassign_consultant,
        name="reassign_consultant",
    ),
    path(
        "projects/<int:project_id>/designer/reassign/",
        reassign_designer,
        name="reassign_designer",
    ),
    path(
        "workshops/<int:organization_id>/status/",
        change_workshop_status,
        name="change_workshop_status",
    ),
    path(
        "workshops/<int:organization_id>/tender-availability/",
        change_workshop_tender_availability,
        name="change_workshop_tender_availability",
    ),
    path("account/", operations_account, name="account"),
    path("users/<int:user_id>/", user_detail, name="user_detail"),
    path(
        "access-requests/<int:request_id>/",
        access_request_detail,
        name="access_request_detail",
    ),
    path(
        "access-requests/<int:request_id>/review/",
        review_access_request,
        name="review_access_request",
    ),
]
