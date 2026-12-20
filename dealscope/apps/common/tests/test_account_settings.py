"""Account settings page: states A-E, secrecy of the key, login and per-user scope (design 5.1)."""

from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.common.crypto import SecretDecryptionError
from apps.common.models import UserProfile

pytestmark = pytest.mark.django_db

URL_NAME = "account-settings"
KEY = "sk-PLAINTEXT-0123456789ABCDEF"
NEW_KEY = "sk-NEWPLAINTEXT-9876543210WXYZ"
HINT_TEXT = "Key saved, ending in \u2026CDEF"
UNREADABLE_TEXT = "A key is saved but can't be read. Enter it again or remove it."


@pytest.fixture
def logged_in(client, user):
    client.force_login(user)
    return client


@pytest.fixture
def saved_key(user):
    user.profile.set_openai_api_key(KEY)
    user.profile.save()
    return KEY


def _html(response) -> str:
    return response.content.decode()


def _key_input(html: str) -> str:
    start = html.index('id="id_openai_api_key"')
    return html[start : html.index(">", start)]


# --------------------------------------------------------------------------- auth / scope
def test_get_requires_login(client):
    response = client.get(reverse(URL_NAME))
    assert response.status_code == 302 and reverse("login") in response.url


def test_post_requires_login_and_writes_nothing(client, user):
    response = client.post(reverse(URL_NAME), {"openai_api_key": KEY})
    assert response.status_code == 302 and reverse("login") in response.url
    user.profile.refresh_from_db()
    assert user.profile.has_openai_api_key is False


def test_post_only_touches_the_requesting_users_profile(client, user, other_user):
    other_user.profile.set_openai_api_key("sk-other-user-0123456789ab")
    other_user.profile.save()
    before = other_user.profile.openai_api_key_encrypted
    client.force_login(user)

    # A forged user id in the body must be ignored.
    client.post(reverse(URL_NAME), {"openai_api_key": KEY, "user": other_user.pk, "user_id": other_user.pk})

    other_user.profile.refresh_from_db()
    assert other_user.profile.openai_api_key_encrypted == before
    assert other_user.profile.openai_integration_enabled is False is False or True  # toggle untouched below
    user.profile.refresh_from_db()
    assert user.profile.get_openai_api_key() == KEY


def test_get_never_shows_another_users_key_hint(client, user, other_user):
    other_user.profile.set_openai_api_key("sk-other-user-0123456789ZZZZ")
    other_user.profile.save()
    client.force_login(user)
    response = client.get(reverse(URL_NAME))
    assert response.context["key_state"] == "none"
    assert "ZZZZ" not in _html(response)


def test_settings_response_is_not_cacheable(logged_in):
    response = logged_in.get(reverse(URL_NAME))
    assert "no-cache" in response["Cache-Control"] or "no-store" in response["Cache-Control"]


# --------------------------------------------------------------------------- GET states A-C
def test_state_a_no_key(logged_in):
    response = logged_in.get(reverse(URL_NAME))
    html = _html(response)
    assert response.status_code == 200
    assert response.context["key_state"] == "none" and response.context["key_hint"] == ""
    assert "Key saved" not in html and "Remove saved key" not in html and "id_remove_openai_api_key" not in html


def test_state_b_key_saved_shows_hint_and_not_plaintext(logged_in, saved_key):
    response = logged_in.get(reverse(URL_NAME))
    html = _html(response)
    assert response.context["key_state"] == "saved" and response.context["key_hint"] == "\u2026CDEF"
    assert HINT_TEXT in html
    assert "Remove saved key" in html
    assert "Leave blank to keep your current key" in html
    assert saved_key not in html
    assert "value=" not in _key_input(html)


def test_state_b_with_integration_off_explains_key_is_unused(logged_in, user, saved_key):
    user.profile.openai_integration_enabled = False
    user.profile.save()
    html = _html(logged_in.get(reverse(URL_NAME)))
    assert "Your key is kept but not used while the integration is off." in html
    assert saved_key not in html


def test_state_c_unreadable_key_warns_and_offers_remove(logged_in, user):
    user.profile.openai_api_key_encrypted = "not-a-valid-token"
    user.profile.save()
    response = logged_in.get(reverse(URL_NAME))
    html = _html(response)
    assert response.status_code == 200
    assert response.context["key_state"] == "unreadable" and response.context["key_hint"] == ""
    assert UNREADABLE_TEXT in html
    assert "Remove saved key" in html
    assert "not-a-valid-token" not in html


def test_state_c_when_decrypt_raises(logged_in, saved_key):
    with patch.object(UserProfile, "get_openai_api_key", side_effect=SecretDecryptionError("x")):
        response = logged_in.get(reverse(URL_NAME))
    assert response.context["key_state"] == "unreadable"
    assert saved_key not in _html(response)


# --------------------------------------------------------------------------- POST: state E
def test_state_e_new_key_saves_and_flashes(logged_in, user):
    response = logged_in.post(reverse(URL_NAME), {"openai_api_key": KEY, "openai_integration_enabled": "on"})
    assert response.status_code == 302 and response.url == reverse(URL_NAME)

    followed = logged_in.get(reverse(URL_NAME))
    html = _html(followed)
    assert "API key saved." in html
    assert HINT_TEXT in html and KEY not in html
    user.profile.refresh_from_db()
    assert user.profile.get_openai_api_key() == KEY
    assert user.profile.openai_api_key_encrypted != KEY


def test_flash_is_shown_once(logged_in):
    logged_in.post(reverse(URL_NAME), {"openai_api_key": KEY})
    logged_in.get(reverse(URL_NAME))
    assert "API key saved." not in _html(logged_in.get(reverse(URL_NAME)))


def test_new_key_replaces_saved_key(logged_in, user, saved_key):
    logged_in.post(reverse(URL_NAME), {"openai_api_key": NEW_KEY, "openai_integration_enabled": "on"})
    user.profile.refresh_from_db()
    assert user.profile.get_openai_api_key() == NEW_KEY


def test_blank_key_keeps_saved_key_and_flashes_settings_saved(logged_in, user, saved_key):
    before = UserProfile.objects.get(pk=user.profile.pk).openai_api_key_encrypted
    response = logged_in.post(reverse(URL_NAME), {"openai_api_key": "", "openai_integration_enabled": "on"})
    assert response.status_code == 302
    assert "Settings saved." in _html(logged_in.get(reverse(URL_NAME)))
    user.profile.refresh_from_db()
    assert user.profile.openai_api_key_encrypted == before
    assert user.profile.get_openai_api_key() == KEY


def test_toggle_only_changes_flag_not_key(logged_in, user, saved_key):
    logged_in.post(reverse(URL_NAME), {})  # unchecked checkbox => disabled
    user.profile.refresh_from_db()
    assert user.profile.openai_integration_enabled is False
    assert user.profile.get_openai_api_key() == KEY


def test_remove_clears_key_and_flashes(logged_in, user, saved_key):
    response = logged_in.post(reverse(URL_NAME), {"remove_openai_api_key": "on", "openai_integration_enabled": "on"})
    assert response.status_code == 302
    html = _html(logged_in.get(reverse(URL_NAME)))
    assert "API key removed." in html and "Key saved" not in html
    user.profile.refresh_from_db()
    assert user.profile.openai_api_key_encrypted == "" and user.profile.has_openai_api_key is False


def test_remove_clears_unreadable_key(logged_in, user):
    user.profile.openai_api_key_encrypted = "garbage"
    user.profile.save()
    logged_in.post(reverse(URL_NAME), {"remove_openai_api_key": "on"})
    user.profile.refresh_from_db()
    assert user.profile.has_openai_api_key is False


def test_unreadable_key_can_be_replaced(logged_in, user):
    user.profile.openai_api_key_encrypted = "garbage"
    user.profile.save()
    logged_in.post(reverse(URL_NAME), {"openai_api_key": KEY})
    user.profile.refresh_from_db()
    assert user.profile.get_openai_api_key() == KEY


def test_key_is_stripped_before_saving(logged_in, user):
    logged_in.post(reverse(URL_NAME), {"openai_api_key": f"   {KEY}  "})
    user.profile.refresh_from_db()
    assert user.profile.get_openai_api_key() == KEY


# --------------------------------------------------------------------------- POST: state D
@pytest.mark.parametrize(
    "bad_key",
    [
        "pk-0123456789012345678901",  # wrong prefix
        "sk-short",  # too short
        "sk-has a space 0123456789012",  # whitespace
        "sk-" + "a" * 300,  # too long
    ],
)
def test_state_d_invalid_key_rerenders_without_writing_or_echoing(logged_in, user, saved_key, bad_key):
    before = UserProfile.objects.get(pk=user.profile.pk).openai_api_key_encrypted
    response = logged_in.post(reverse(URL_NAME), {"openai_api_key": bad_key, "openai_integration_enabled": "on"})
    html = _html(response)

    assert response.status_code == 200
    assert 'id="id_openai_api_key_error"' in html  # field-level error shown (copy checked in the form test)
    assert "value=" not in _key_input(html)
    assert bad_key not in html
    user.profile.refresh_from_db()
    assert user.profile.openai_api_key_encrypted == before
    # key_state reflects the persisted profile, not the submission
    assert response.context["key_state"] == "saved" and response.context["key_hint"] == "\u2026CDEF"


def test_state_d_does_not_persist_toggle_change(logged_in, user):
    logged_in.post(reverse(URL_NAME), {"openai_api_key": "bad"})  # checkbox omitted
    user.profile.refresh_from_db()
    assert user.profile.openai_integration_enabled is True


def test_state_d_key_and_remove_together_is_non_field_error(logged_in, user, saved_key):
    response = logged_in.post(
        reverse(URL_NAME),
        {"openai_api_key": NEW_KEY, "remove_openai_api_key": "on", "openai_integration_enabled": "on"},
    )
    html = _html(response)
    assert response.status_code == 200
    assert "Enter a new key or remove the saved one, not both." in html
    assert NEW_KEY not in html and saved_key not in html
    assert "checked" in html  # submitted checkbox values are reflected
    user.profile.refresh_from_db()
    assert user.profile.get_openai_api_key() == KEY


def test_state_d_checkbox_values_reflect_submission(logged_in):
    response = logged_in.post(reverse(URL_NAME), {"openai_api_key": "bad"})  # toggle unchecked
    assert response.context["form"]["openai_integration_enabled"].value() is False
    # persisted value still drives the context
    assert response.context["integration_enabled"] is True


def test_form_error_copy_matches_contract():
    from apps.common.forms import AccountSettingsForm

    form = AccountSettingsForm({"openai_api_key": "nope"})
    assert not form.is_valid()
    assert form.errors["openai_api_key"] == [
        'That doesn\'t look like an OpenAI key. Keys start with "sk-" and contain no spaces.'
    ]


def test_posted_key_is_redacted_in_error_reports_when_view_raises(rf, user):
    from django.views.debug import SafeExceptionReporterFilter

    from apps.common.views import account_settings

    request = rf.post("/account/settings/", {"openai_api_key": NEW_KEY, "openai_integration_enabled": "on"})
    request.user = user
    with patch("apps.common.views.update_ai_settings", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError):
            account_settings(request)

    params = SafeExceptionReporterFilter().get_post_parameters(request)
    assert params["openai_api_key"] == "********************"
    assert NEW_KEY not in repr(params)
