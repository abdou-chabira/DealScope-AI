"""Symmetric encryption for secrets stored in the database (Fernet / MultiFernet).

Keys come from ``settings.FIELD_ENCRYPTION_KEYS``; the first encrypts, all decrypt.
Neither plaintext nor ciphertext is ever logged here.
"""

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class SecretDecryptionError(Exception):
    """The stored token cannot be decrypted with any configured key."""


@lru_cache(maxsize=1)
def _cipher() -> MultiFernet:
    keys = list(getattr(settings, "FIELD_ENCRYPTION_KEYS", []) or [])
    if not keys:
        raise ImproperlyConfigured("FIELD_ENCRYPTION_KEYS is not set")
    return MultiFernet([Fernet(key) for key in keys])


def encrypt_secret(plaintext: str) -> str:
    return _cipher().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str) -> str:
    try:
        return _cipher().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeError):
        raise SecretDecryptionError("Stored secret could not be decrypted") from None
