from django.urls import path
from . import views


urlpatterns = [
    path("status/", views.status_page, name="status"),
    path("status/run-checks/", views.run_status_checks_now, name="status-run-checks"),
    path("home/", views.home_page, name="home"),
    path("", views.intro_page, name="intro"),
]
