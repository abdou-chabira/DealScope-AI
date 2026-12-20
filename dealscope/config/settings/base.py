import os
from pathlib import Path

import dj_database_url
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "change-me")
DEBUG = False
ALLOWED_HOSTS = [
    host.strip() for host in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "apps.organizations",
    "apps.companies",
    "apps.insights",
    "apps.outreach",
    "apps.analysis",
    "apps.signals",
    "apps.common",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.common.middleware.ContentSecurityPolicyMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# Prefer a single DATABASE_URL (e.g. RDS connection string) when provided,
# otherwise fall back to discrete DB_* environment variables.
if os.getenv("DATABASE_URL"):
    DATABASES = {
        "default": dj_database_url.config(
            default=os.getenv("DATABASE_URL"),
            conn_max_age=int(os.getenv("DB_CONN_MAX_AGE", "600")),
            ssl_require=os.getenv("DB_SSL_REQUIRE", "False").lower() == "true",
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": os.getenv("DB_ENGINE", "django.db.backends.postgresql"),
            "NAME": os.getenv("DB_NAME", "dealscope"),
            "USER": os.getenv("DB_USER", "dealscope"),
            "PASSWORD": os.getenv("DB_PASSWORD", "dealscope"),
            "HOST": os.getenv("DB_HOST", "db"),
            "PORT": os.getenv("DB_PORT", "5432"),
            "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "600")),
        }
    }

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# Prod overrides "staticfiles" to whitenoise's compressed-manifest storage.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
    # Per-user spend limits for costly endpoints; applied via ScopedRateThrottle on the views.
    "DEFAULT_THROTTLE_RATES": {
        "ai_pipeline": os.getenv("THROTTLE_RATE_AI_PIPELINE", "10/hour"),
        "ai_refresh": os.getenv("THROTTLE_RATE_AI_REFRESH", "30/hour"),
    },
}

# Comma-separated Fernet keys. The first encrypts, all decrypt (rotation). See apps/common/crypto.py.
FIELD_ENCRYPTION_KEYS = [k.strip() for k in os.getenv("FIELD_ENCRYPTION_KEYS", "").split(",") if k.strip()]

# Throttle counters must be shared across workers in production (Redis); LocMem otherwise.
if os.getenv("CACHE_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": os.getenv("CACHE_URL")}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
FALLBACK_AI_API_KEY = os.getenv("FALLBACK_AI_API_KEY", "")
FALLBACK_AI_MODEL = os.getenv("FALLBACK_AI_MODEL", "llama-3.3-70b-versatile")
FALLBACK_AI_BASE_URL = os.getenv("FALLBACK_AI_BASE_URL", "https://api.groq.com/openai/v1")

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://redis:6379/0")
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "redis://redis:6379/1")
# Backstop above safe_get's own deadline: a stuck task must not hold a worker slot forever.
CELERY_TASK_SOFT_TIME_LIMIT = int(os.getenv("CELERY_TASK_SOFT_TIME_LIMIT", "120"))
CELERY_TASK_TIME_LIMIT = int(os.getenv("CELERY_TASK_TIME_LIMIT", "150"))
CELERY_BEAT_SCHEDULE = {
    "collect-signals-daily": {
        "task": "apps.signals.tasks.collect_signals_for_all_companies",
        "schedule": crontab(hour=1, minute=0),
    },
    "track-competitor-changes-daily": {
        "task": "apps.analysis.tasks.track_all_competitor_changes",
        "schedule": crontab(hour=1, minute=30),
    },
    "recalculate-buyer-readiness-daily": {
        "task": "apps.insights.tasks.recalculate_buyer_readiness_scores_daily",
        "schedule": crontab(hour=2, minute=0),
    },
}

LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/accounts/login/"

# Content-Security-Policy (see docs/specs/ssrf-and-outreach-xss/design.md). Enforced by default;
# CSP_REPORT_ONLY=true is a rollback switch only.
CSP_REPORT_ONLY = os.getenv("CSP_REPORT_ONLY", "false").lower() in {"1", "true", "yes"}
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)

# Outbound fetch limits for apps.common.services.safe_fetch.
SAFE_FETCH_MAX_BYTES = int(os.getenv("SAFE_FETCH_MAX_BYTES", str(2 * 1024 * 1024)))
SAFE_FETCH_MAX_REDIRECTS = int(os.getenv("SAFE_FETCH_MAX_REDIRECTS", "3"))
