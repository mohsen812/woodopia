import os
from .settings import *

SECRET_KEY = os.environ["FEEMAAS_SECRET_KEY"]
DEBUG = False

ALLOWED_HOSTS = [x.strip() for x in os.environ.get("FEEMAAS_ALLOWED_HOSTS", "").split(",") if x.strip()]
CSRF_TRUSTED_ORIGINS = [x.strip() for x in os.environ.get("FEEMAAS_CSRF_TRUSTED_ORIGINS", "").split(",") if x.strip()]

DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": os.environ["FEEMAAS_DB_NAME"],
    "USER": os.environ["FEEMAAS_DB_USER"],
    "PASSWORD": os.environ["FEEMAAS_DB_PASSWORD"],
    "HOST": os.environ["FEEMAAS_DB_HOST"],
    "PORT": os.environ.get("FEEMAAS_DB_PORT", "5432"),
    "CONN_MAX_AGE": 60,
}}

STATIC_URL = "/static/"
STATIC_ROOT = os.environ.get("FEEMAAS_STATIC_ROOT", str(BASE_DIR.parent / "static"))
MEDIA_URL = "/media/"
MEDIA_ROOT = os.environ.get("FEEMAAS_MEDIA_ROOT", "/app/media")

MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
STATICFILES_STORAGE = "whitenoise.storage.CompressedStaticFilesStorage"

WHITENOISE_USE_FINDERS = True

CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOWED_ORIGINS = [x.strip() for x in os.environ.get("FEEMAAS_CORS_ALLOWED_ORIGINS", "").split(",") if x.strip()]

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = os.environ.get("FEEMAAS_SECURE_SSL_REDIRECT", "true").lower() == "true"
COOKIE_SECURE = os.environ.get("FEEMAAS_COOKIE_SECURE", "true").lower() == "true"
SESSION_COOKIE_SECURE = COOKIE_SECURE
CSRF_COOKIE_SECURE = COOKIE_SECURE

# Shared database cache for authentication rate limiting.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
        "TIMEOUT": 900,
        "OPTIONS": {
            "MAX_ENTRIES": 10000,
        },
    },
}

AUTHENTICATION_BACKENDS = [
    "users.backends.EmailOrUsernameBackend",
]

# Production email — Runflare SMTP
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = os.environ.get("FEENET_EMAIL_HOST", "smtp-ir-01.runflare.com")
EMAIL_PORT = int(os.environ.get("FEENET_EMAIL_PORT", "465"))
EMAIL_HOST_USER = os.environ.get("FEENET_EMAIL_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("FEENET_EMAIL_PASSWORD", "")
EMAIL_USE_SSL = os.environ.get("FEENET_EMAIL_USE_SSL", "true").lower() == "true"
EMAIL_USE_TLS = os.environ.get("FEENET_EMAIL_USE_TLS", "false").lower() == "true"
DEFAULT_FROM_EMAIL = os.environ.get("FEENET_DEFAULT_FROM_EMAIL", "accounts@feenet.online")
SERVER_EMAIL = DEFAULT_FROM_EMAIL

if EMAIL_USE_SSL and EMAIL_USE_TLS:
    raise ValueError("FEENET email configuration cannot enable SSL and TLS simultaneously")

EMAIL_TIMEOUT = 15
