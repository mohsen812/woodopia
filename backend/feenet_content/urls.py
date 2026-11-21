from django.urls import path

from . import views


app_name = "feenet_content"

urlpatterns = [
    path("", views.studio_dashboard, name="dashboard"),
    path("stats/", views.stats_manage, name="stats_manage"),
    path("stats/publish/", views.stats_publish, name="stats_publish"),
    path("stats/revisions/", views.stats_revisions, name="stats_revisions"),
    path(
        "stats/revisions/<int:revision_id>/restore/",
        views.stats_restore_revision,
        name="stats_restore_revision",
    ),

    path("media/", views.media_list, name="media_list"),
    path("media/upload/", views.media_upload, name="media_upload"),
    path("media/<int:media_id>/edit/", views.media_edit, name="media_edit"),

    path("pages/", views.page_list, name="page_list"),
    path("pages/new/", views.page_create, name="page_create"),
    path("pages/<int:page_id>/edit/", views.page_edit, name="page_edit"),
    path(
        "pages/<int:page_id>/revisions/",
        views.page_revisions,
        name="page_revisions",
    ),
    path(
        "pages/<int:page_id>/publish/",
        views.page_publish,
        name="page_publish",
    ),
    path(
        "pages/<int:page_id>/archive/",
        views.page_archive,
        name="page_archive",
    ),
    path(
        "pages/<int:page_id>/revisions/<int:revision_id>/restore/",
        views.page_restore_revision,
        name="page_restore_revision",
    ),
]
