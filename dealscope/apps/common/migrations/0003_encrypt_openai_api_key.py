from django.db import migrations, models

from apps.common.crypto import decrypt_secret, encrypt_secret


def encrypt_existing_keys(apps, schema_editor):
    UserProfile = apps.get_model("common", "UserProfile")
    for profile in UserProfile.objects.exclude(openai_api_key="").iterator():
        profile.openai_api_key_encrypted = encrypt_secret(profile.openai_api_key.strip())
        profile.save(update_fields=["openai_api_key_encrypted"])


# WARNING: rolling back writes the plaintext API keys back into the database.
# Intended only for an explicit operator rollback.
def decrypt_existing_keys(apps, schema_editor):
    UserProfile = apps.get_model("common", "UserProfile")
    for profile in UserProfile.objects.exclude(openai_api_key_encrypted="").iterator():
        profile.openai_api_key = decrypt_secret(profile.openai_api_key_encrypted)
        profile.save(update_fields=["openai_api_key"])


class Migration(migrations.Migration):
    dependencies = [
        ("common", "0002_userprofile_openai_integration_enabled"),
    ]

    operations = [
        migrations.AddField(
            model_name="userprofile",
            name="openai_api_key_encrypted",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.RunPython(encrypt_existing_keys, decrypt_existing_keys),
        migrations.RemoveField(model_name="userprofile", name="openai_api_key"),
    ]
