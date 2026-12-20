from .base import *

DEBUG = True
ALLOWED_HOSTS = ["*"]
DATABASES["default"] = {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": BASE_DIR / "db.sqlite3",
}

# Derive a stable dev-only encryption key from SECRET_KEY when none is configured.
# If SECRET_KEY changes, previously saved API keys become unreadable.
if not FIELD_ENCRYPTION_KEYS:
    import base64
    import hashlib

    FIELD_ENCRYPTION_KEYS = [base64.urlsafe_b64encode(hashlib.sha256(SECRET_KEY.encode()).digest()).decode()]
