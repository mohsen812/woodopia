from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from feenet_content.views import public_page, public_media_asset

urlpatterns = [
    path("api/access/", include("access.urls")),
    path("operations/", include("operations.urls")),
    path("studio/", include("feenet_content.urls")),
    path("studio-media/<path:file_path>", public_media_asset, name="public_media_asset"),

    path(
        "",
        include("home.urls")
    ),
path(
    "users/",
    include("users.urls")
),
    path(
        "accounts/",
        include("users.urls")
    ),
    path('admin/', admin.site.urls),

    path(
        'api/organizations/',
        include('organizations.urls')
    ),

    path(
        'projects/',
        include('projects.urls')
    ),
    path(
    "api/projects/",
    include("projects.urls")
    ),
    path(
    "api/tenders/",
    include("tenders.urls")
    ),
    path(
    "api/workspace/",
    include("workspace.urls")
    ),
    path(
        "api/chat/",
        include("chat.urls")
    ),
    path(
    "workspace/",
    include("workspace.urls")
    ),
    
]
urlpatterns += static(
    settings.MEDIA_URL,
    document_root=settings.MEDIA_ROOT
)

# Public CMS pages: keep this catch-all after all fixed application routes.
urlpatterns += [
    re_path(
        r"^(?!studio/?$|admin/?$|users/?$|accounts/?$|operations/?$|workspace/?$|projects/?$|api/?$|static/?$|media/?$)(?P<slug>[-\w]+)/?$",
        public_page,
        name="public_page",
    ),
]
