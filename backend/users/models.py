import os
import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


def user_avatar_upload_to(instance, filename):
    extension = os.path.splitext(filename)[1].lower()
    if extension not in ('.jpg', '.jpeg', '.png', '.webp'):
        extension = '.jpg'
    return 'profile/avatars/{}{}'.format(uuid.uuid4().hex, extension)


class User(AbstractUser):
    email = models.EmailField(unique=True)

    avatar = models.ImageField(
        upload_to=user_avatar_upload_to,
        blank=True,
        null=True,
    )

    phone = models.CharField(
        max_length=20,
        blank=True,
        null=True
    )

    google_id = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )

    is_email_verified = models.BooleanField(
        default=False
    )

    is_phone_verified = models.BooleanField(
        default=False
    )

    def __str__(self):
        return self.email
