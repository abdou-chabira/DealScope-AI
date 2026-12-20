import os

from .base import *  # noqa: F401,F403

DEBUG = False

# --- Hosts / CSRF ---------------------------------------------------------
ALLOWED_HOSTS = [host.strip() for host in os.getenv("DJANGO_ALLOWED_HOSTS", "").split(",") if host.strip()]
CSRF_TRUSTED_ORIGINS = [
    origin.strip() for origin in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if origin.strip()
]

# Fail fast if the secret key was not overridden in production.
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "change-me")
if SECRET_KEY == "change-me":
    raise RuntimeError("DJANGO_SECRET_KEY must be set to a strong, unique value in production.")

# --- Static files (whitenoise, compressed + hashed manifest) --------------
STORAGES["staticfiles"]["BACKEND"] = "whitenoise.storage.CompressedManifestStaticFilesStorage"  # noqa: F405

# --- TLS / proxy ----------------------------------------------------------
# nginx (and/or an ELB) terminates TLS and forwards X-Forwarded-Proto.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = os.getenv("DJANGO_SECURE_SSL_REDIRECT", "True").lower() == "true"

# --- Cookies --------------------------------------------------------------
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True

# --- HSTS -----------------------------------------------------------------
SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_SECURE_HSTS_SECONDS", "31536000"))  # 1 year
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

# --- Misc hardening -------------------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# Browsable API off in production (JSON only).
# Merge into the base dict so the throttle rates are kept.
REST_FRAMEWORK = {  # noqa: F405
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
}

# --- Field encryption (per-user API keys) ---------------------------------
# Web AND Celery workers need this. Refuse to boot without valid keys.
if not FIELD_ENCRYPTION_KEYS:  # noqa: F405
    raise RuntimeError("FIELD_ENCRYPTION_KEYS must be set (comma-separated Fernet keys) in production.")
from cryptography.fernet import Fernet  # noqa: E402

for _key in FIELD_ENCRYPTION_KEYS:  # noqa: F405
    try:
        Fernet(_key)
    except (ValueError, TypeError) as exc:
        raise RuntimeError("FIELD_ENCRYPTION_KEYS contains a malformed Fernet key.") from exc

# --- Cache (shared throttle counters across workers) ----------------------
CACHES = {  # noqa: F405
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": os.getenv("CACHE_URL", "redis://redis:6379/2"),
    }
}

# --- Logging: send everything to stdout/stderr for `docker logs` ----------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {"format": "[{asctime}] {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "verbose"},
    },
    "root": {"handlers": ["console"], "level": os.getenv("DJANGO_LOG_LEVEL", "INFO")},
    "loggers": {
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
    },
}
