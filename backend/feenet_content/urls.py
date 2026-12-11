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

    # Homepage sections CMS
    path("sections/", views.sections_list, name="sections_list"),
    path("sections/new/", views.section_create, name="section_create"),
    path("sections/<int:section_id>/edit/", views.section_edit, name="section_edit"),
    path("sections/<int:section_id>/publish/", views.section_publish, name="section_publish"),
    path("sections/<int:section_id>/revisions/", views.section_revisions, name="section_revisions"),
    path(
        "sections/<int:section_id>/revisions/<int:revision_id>/restore/",
        views.section_restore_revision,
        name="section_restore_revision",
    ),

    # Dedicated Hero editor
    path("hero/", views.hero_manage, name="hero_manage"),
    path("hero/publish/", views.hero_publish, name="hero_publish"),
    path("hero/revisions/", views.hero_revisions, name="hero_revisions"),
    path(
        "hero/revisions/<int:revision_id>/restore/",
        views.hero_restore_revision,
        name="hero_restore_revision",
    ),

    # Dedicated Header CMS
    path("header/", views.header_manage, name="header_manage"),
    path("header/publish/", views.header_publish, name="header_publish"),
    path("header/revisions/", views.header_revisions, name="header_revisions"),
    path("header/revisions/<int:revision_id>/restore/", views.header_restore_revision, name="header_restore_revision"),

    # Dedicated Footer CMS
    path("footer/", views.footer_manage, name="footer_manage"),
    path("footer/publish/", views.footer_publish, name="footer_publish"),
    path("footer/revisions/", views.footer_revisions, name="footer_revisions"),
    path(
        "footer/revisions/<int:revision_id>/restore/",
        views.footer_restore_revision,
        name="footer_restore_revision",
    ),
]
