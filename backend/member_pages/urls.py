from django.urls import path

from .views import (
    MemberPageManageView,
    MemberPageFilesView,
    MemberPageFileDeleteView,
    MemberPageFilePreviewView,
    MemberPageLinksView,
    MemberPageLinkDetailView,
    MemberPageStatusView,
)


app_name = "member_pages"

urlpatterns = [
    path("", MemberPageManageView.as_view(), name="manage"),
    path("links/", MemberPageLinksView.as_view(), name="links"),
    path("links/<int:link_id>/", MemberPageLinkDetailView.as_view(), name="link-detail"),
    path("publish/", MemberPageStatusView.as_view(), {"action": "publish"}, name="publish"),
    path("disable/", MemberPageStatusView.as_view(), {"action": "disable"}, name="disable"),
    path("files/", MemberPageFilesView.as_view(), name="files"),
    path(
        "files/preview/<str:kind>/",
        MemberPageFilePreviewView.as_view(),
        {"asset_id": None},
        name="file-preview",
    ),
    path(
        "files/preview/assets/<int:asset_id>/",
        MemberPageFilePreviewView.as_view(),
        {"kind": "assets"},
        name="asset-preview",
    ),

    path(
        "files/<str:kind>/",
        MemberPageFileDeleteView.as_view(),
        name="file-delete",
    ),
    path(
        "files/assets/<int:asset_id>/",
        MemberPageFileDeleteView.as_view(),
        {"kind": "assets"},
        name="asset-delete",
    ),
]
