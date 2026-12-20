"""Single place that decides which OpenAI key / permission applies, and persists account AI settings."""

import logging
from typing import NamedTuple

from django.contrib.auth.base_user import AbstractBaseUser
from django.views.decorators.debug import sensitive_variables

from apps.common.crypto import SecretDecryptionError
from apps.common.models import UserProfile

logger = logging.getLogger(__name__)


class AICredentials(NamedTuple):
    api_key: str
    allow_openai: bool


def resolve_ai_credentials(owner: AbstractBaseUser | None) -> AICredentials:
    """Return the owner's (api_key, allow_openai). Empty key means "use the platform key"."""
    if owner is None:
        return AICredentials("", True)
    profile = getattr(owner, "profile", None)
    if profile is None:
        return AICredentials("", True)
    if not profile.openai_integration_enabled:
        return AICredentials("", False)
    try:
        return AICredentials(profile.get_openai_api_key(), True)
    except SecretDecryptionError:
        logger.warning("Stored OpenAI key for user %s is unreadable", owner.pk)
        return AICredentials("", True)


@sensitive_variables("new_api_key")
def update_ai_settings(profile: UserProfile, *, enabled: bool, new_api_key: str, remove_api_key: bool) -> str:
    """Persist the account AI settings and return the flash message for the view.

    A blank new key keeps the current one unless ``remove_api_key`` is set.
    """
    profile.openai_integration_enabled = enabled
    fields = ["openai_integration_enabled", "updated_at"]
    if new_api_key:
        profile.set_openai_api_key(new_api_key)
        fields.append("openai_api_key_encrypted")
        message = "API key saved."
    elif remove_api_key:
        profile.set_openai_api_key("")
        fields.append("openai_api_key_encrypted")
        message = "API key removed."
    else:
        message = "Settings saved."
    profile.save(update_fields=fields)
    return message
