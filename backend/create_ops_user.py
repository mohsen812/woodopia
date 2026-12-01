from getpass import getpass
import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.contrib.auth import get_user_model

User = get_user_model()
username = "opadmin_sup"

if User.objects.filter(username=username).exists():
    print("ERROR: username already exists; no changes made.")
else:
    password = getpass("New password: ")
    confirm = getpass("Confirm password: ")

    if not password:
        print("ERROR: password cannot be empty.")
    elif password != confirm:
        print("ERROR: passwords do not match.")
    else:
        user = User.objects.create_user(
            username=username,
            password=password,
            is_active=True,
            is_staff=False,
            is_superuser=False,
        )
        print("USER CREATED:", user.username)
        print("IS_STAFF:", user.is_staff)
        print("IS_SUPERUSER:", user.is_superuser)
