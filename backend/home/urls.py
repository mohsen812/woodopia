from django.urls import path
from . import views


urlpatterns = [
    path("status/", views.status_page, name="status"),
    path("home/", views.home_page, name="home"),
    path("", views.intro_page, name="intro"),
]
