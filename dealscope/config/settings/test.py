"""Settings for the pytest suite: fast, isolated, no network."""

from .base import *  # noqa: F401,F403

DEBUG = False
SECRET_KEY = "test-only-secret-key"
ALLOWED_HOSTS = ["testserver", "localhost"]

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}

# Tasks are enqueued to an in-memory broker and never executed unless a test does so explicitly.
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"
CELERY_TASK_ALWAYS_EAGER = False

# Never call real LLM providers from tests.
OPENAI_API_KEY = ""
FALLBACK_AI_API_KEY = ""

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Fixed, test-only Fernet key (never read from the environment).
FIELD_ENCRYPTION_KEYS = ["e5N4FJfktW2crXejBtb20P4XHvp3Oh0alCmAlVewejI="]

# Throttle counters live in process memory; no Redis in tests.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
