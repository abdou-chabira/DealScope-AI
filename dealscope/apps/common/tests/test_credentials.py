"""Crypto round trip and the shared AI-credentials resolver."""

from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from apps.common import crypto
from apps.common.crypto import SecretDecryptionError, decrypt_secret, encrypt_secret
from apps.common.services import credentials
from apps.common.services.credentials import AICredentials, resolve_ai_credentials


def test_encrypt_round_trip_and_ciphertext_differs():
    token = encrypt_secret("sk-secret-value")
    assert token != "sk-secret-value" and "sk-secret-value" not in token
    assert decrypt_secret(token) == "sk-secret-value"


def test_bad_token_raises_decryption_error():
    with pytest.raises(SecretDecryptionError):
        decrypt_secret("not-a-token")


def test_empty_key_list_is_improperly_configured(settings):
    settings.FIELD_ENCRYPTION_KEYS = []
    crypto._cipher.cache_clear()
    try:
        with pytest.raises(ImproperlyConfigured):
            encrypt_secret("x")
    finally:
        crypto._cipher.cache_clear()


def test_multifernet_decrypts_token_made_with_old_key(settings):
    from cryptography.fernet import Fernet

    old = settings.FIELD_ENCRYPTION_KEYS[0]
    token = encrypt_secret("sk-old")
    settings.FIELD_ENCRYPTION_KEYS = [Fernet.generate_key().decode(), old]
    crypto._cipher.cache_clear()
    try:
        assert decrypt_secret(token) == "sk-old"
    finally:
        settings.FIELD_ENCRYPTION_KEYS = [old]
        crypto._cipher.cache_clear()


@pytest.mark.django_db
def test_profile_stores_only_ciphertext(user):
    profile = user.profile
    profile.set_openai_api_key("  sk-abc  ")
    assert profile.openai_api_key_encrypted != "sk-abc"
    assert profile.get_openai_api_key() == "sk-abc"
    profile.set_openai_api_key("")
    assert profile.has_openai_api_key is False


def test_resolver_without_owner():
    assert resolve_ai_credentials(None) == AICredentials("", True)


@pytest.mark.django_db
def test_resolver_returns_key_when_enabled(user):
    user.profile.set_openai_api_key("sk-user")
    assert resolve_ai_credentials(user) == ("sk-user", True)


@pytest.mark.django_db
def test_resolver_disabled_does_not_decrypt(user):
    user.profile.set_openai_api_key("sk-user")
    user.profile.openai_integration_enabled = False
    with patch.object(type(user.profile), "get_openai_api_key") as get_key:
        assert resolve_ai_credentials(user) == ("", False)
    get_key.assert_not_called()


@pytest.mark.django_db
def test_resolver_unreadable_falls_back_and_logs_without_key(user, caplog):
    user.profile.openai_api_key_encrypted = "garbage"
    with caplog.at_level("WARNING", logger=credentials.__name__):
        assert resolve_ai_credentials(user) == ("", True)
    assert "unreadable" in caplog.text and "garbage" not in caplog.text
    assert settings.FIELD_ENCRYPTION_KEYS[0] not in caplog.text
