from django.contrib.auth import get_user_model
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver

from .crypto import decrypt_secret, encrypt_secret

User = get_user_model()


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    openai_integration_enabled = models.BooleanField(default=True)
    # Fernet token (see apps/common/crypto.py); "" means no key saved. Never expose or log.
    openai_api_key_encrypted = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Profile: {self.user.username}"

    @property
    def has_openai_api_key(self) -> bool:
        return bool(self.openai_api_key_encrypted)

    def set_openai_api_key(self, raw: str) -> None:
        """Encrypt and assign the key ("" clears it). Does not save."""
        raw = (raw or "").strip()
        self.openai_api_key_encrypted = encrypt_secret(raw) if raw else ""

    def get_openai_api_key(self) -> str:
        """Return the plaintext key ("" if none). Raises SecretDecryptionError if unreadable."""
        if not self.openai_api_key_encrypted:
            return ""
        return decrypt_secret(self.openai_api_key_encrypted)


@receiver(post_save, sender=User)
def create_user_profile(sender, instance: User, created: bool, **kwargs) -> None:
    if created:
        UserProfile.objects.create(user=instance)


@receiver(post_save, sender=User)
def save_user_profile(sender, instance: User, **kwargs) -> None:
    if hasattr(instance, "profile"):
        instance.profile.save()
