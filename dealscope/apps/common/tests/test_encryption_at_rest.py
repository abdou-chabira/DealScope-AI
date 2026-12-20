"""Ciphertext at rest, key rotation, and the 0003 data migration (design 4.1, 4.2)."""

import pytest
from cryptography.fernet import Fernet
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.common import crypto
from apps.common.crypto import SecretDecryptionError, decrypt_secret, encrypt_secret
from apps.common.models import UserProfile

SECRET = "sk-at-rest-0123456789abcdef"


@pytest.mark.django_db
def test_database_column_holds_ciphertext_never_plaintext(user):
    user.profile.set_openai_api_key(f"  {SECRET}  ")
    user.profile.save()

    with connection.cursor() as cursor:
        cursor.execute("SELECT openai_api_key_encrypted FROM common_userprofile WHERE id = %s", [user.profile.pk])
        (raw,) = cursor.fetchone()

    assert raw and SECRET not in raw
    assert decrypt_secret(raw) == SECRET  # also proves .strip() before encrypting


@pytest.mark.django_db
def test_plaintext_column_no_longer_exists():
    columns = {
        c.name for c in connection.introspection.get_table_description(connection.cursor(), "common_userprofile")
    }
    assert "openai_api_key" not in columns and "openai_api_key_encrypted" in columns


@pytest.mark.django_db
def test_clearing_key_stores_empty_string(user):
    user.profile.set_openai_api_key(SECRET)
    user.profile.set_openai_api_key("")
    user.profile.save()
    assert UserProfile.objects.get(pk=user.profile.pk).openai_api_key_encrypted == ""
    assert user.profile.get_openai_api_key() == ""


def test_encryption_is_nondeterministic():
    assert encrypt_secret(SECRET) != encrypt_secret(SECRET)


@pytest.fixture
def rotated_keys(settings):
    old = settings.FIELD_ENCRYPTION_KEYS[0]
    new = Fernet.generate_key().decode()
    yield old, new
    settings.FIELD_ENCRYPTION_KEYS = [old]
    crypto._cipher.cache_clear()


@pytest.mark.django_db
def test_row_written_with_old_key_still_decrypts_after_rotation(user, settings, rotated_keys):
    old, new = rotated_keys
    user.profile.set_openai_api_key(SECRET)
    user.profile.save()

    settings.FIELD_ENCRYPTION_KEYS = [new, old]
    crypto._cipher.cache_clear()

    assert UserProfile.objects.get(pk=user.profile.pk).get_openai_api_key() == SECRET


def test_new_writes_use_first_key_after_rotation(settings, rotated_keys):
    old, new = rotated_keys
    settings.FIELD_ENCRYPTION_KEYS = [new, old]
    crypto._cipher.cache_clear()
    token = encrypt_secret(SECRET)
    assert Fernet(new).decrypt(token.encode()).decode() == SECRET
    with pytest.raises(Exception):
        Fernet(old).decrypt(token.encode())


def test_token_is_unreadable_once_its_key_is_removed(settings, rotated_keys):
    _old, new = rotated_keys
    token = encrypt_secret(SECRET)
    settings.FIELD_ENCRYPTION_KEYS = [new]
    crypto._cipher.cache_clear()
    with pytest.raises(SecretDecryptionError):
        decrypt_secret(token)


# --------------------------------------------------------------------------- migration 0003
BEFORE = [("common", "0002_userprofile_openai_integration_enabled")]
AFTER = [("common", "0003_encrypt_openai_api_key")]


def _migrate(targets):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


@pytest.fixture
def migration_db(transactional_db):
    yield
    _migrate([("common", "0003_encrypt_openai_api_key")])  # always leave the schema at head


@pytest.mark.django_db(transaction=True)
def test_migration_0003_forward_encrypts_existing_plaintext_and_backward_restores(migration_db):
    old_apps = _migrate(BEFORE)
    User = old_apps.get_model("auth", "User")
    OldProfile = old_apps.get_model("common", "UserProfile")
    keyed = User.objects.create(username="keyed")
    padded = User.objects.create(username="padded")
    empty = User.objects.create(username="empty")
    OldProfile.objects.create(user=keyed, openai_api_key=SECRET)
    OldProfile.objects.create(user=padded, openai_api_key=f"  {SECRET}-pad  ")
    OldProfile.objects.create(user=empty, openai_api_key="")

    new_apps = _migrate(AFTER)
    NewProfile = new_apps.get_model("common", "UserProfile")
    assert not hasattr(NewProfile, "openai_api_key")
    rows = {p.user.username: p.openai_api_key_encrypted for p in NewProfile.objects.select_related("user")}
    assert SECRET not in rows["keyed"] and decrypt_secret(rows["keyed"]) == SECRET
    assert decrypt_secret(rows["padded"]) == f"{SECRET}-pad"
    assert rows["empty"] == ""

    restored_apps = _migrate(BEFORE)
    RestoredProfile = restored_apps.get_model("common", "UserProfile")
    restored = {p.user.username: p.openai_api_key for p in RestoredProfile.objects.select_related("user")}
    assert restored == {"keyed": SECRET, "padded": f"{SECRET}-pad", "empty": ""}


@pytest.mark.django_db(transaction=True)
def test_migration_0003_backward_raises_when_a_token_cannot_be_decrypted(migration_db):
    _migrate(AFTER)
    executor = MigrationExecutor(connection)
    apps = executor.loader.project_state(AFTER).apps
    User = apps.get_model("auth", "User")
    Profile = apps.get_model("common", "UserProfile")
    Profile.objects.create(user=User.objects.create(username="broken"), openai_api_key_encrypted="garbage")

    with pytest.raises(SecretDecryptionError):
        _migrate(BEFORE)
