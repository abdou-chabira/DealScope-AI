"""Server-rendered views: health check, dashboard, signup, account settings, key secrecy."""

from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.common.models import UserProfile

pytestmark = pytest.mark.django_db


def test_healthz_reports_ok(client):
    response = client.get(reverse("healthz"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "no-cache" in response["Cache-Control"]


def test_healthz_does_not_leak_exception_text(client):
    with patch("apps.common.views.connection.cursor", side_effect=RuntimeError("secret dsn host=10.0.0.5")):
        response = client.get(reverse("healthz"))
    assert response.status_code == 503
    assert response.json() == {"status": "error"}
    assert "secret" not in response.content.decode()


def test_home_renders_for_anonymous_user(client):
    assert client.get(reverse("home")).status_code == 200


def test_home_lists_only_own_companies(client, user, company, foreign_company):
    client.force_login(user)
    response = client.get(reverse("home"))

    assert list(response.context["companies"]) == [company]


def test_new_users_get_a_profile_automatically(user):
    profile = UserProfile.objects.get(user=user)
    assert profile.openai_integration_enabled is True
    assert profile.openai_api_key_encrypted == "" and profile.get_openai_api_key() == ""


def test_signup_creates_user_and_logs_in(client):
    response = client.post(
        reverse("signup"),
        {"username": "newbie", "email": "", "password1": "S3cure-pass-phrase!", "password2": "S3cure-pass-phrase!"},
    )

    assert response.status_code == 302
    assert response.url == reverse("home")
    assert get_user_model().objects.filter(username="newbie").exists()
    assert "_auth_user_id" in client.session


def test_signup_rejects_mismatched_passwords(client):
    response = client.post(
        reverse("signup"), {"username": "newbie", "password1": "S3cure-pass-phrase!", "password2": "different-pass!"}
    )
    assert response.status_code == 200
    assert not get_user_model().objects.filter(username="newbie").exists()


def test_signup_redirects_authenticated_users(client, user):
    client.force_login(user)
    assert client.get(reverse("signup")).status_code == 302


def test_account_settings_requires_login(client):
    response = client.get(reverse("account-settings"))
    assert response.status_code == 302
    assert reverse("login") in response.url


def test_account_settings_saves_key_and_toggle(client, user):
    client.force_login(user)
    response = client.post(
        reverse("account-settings"), {"openai_api_key": "sk-new-0123456789abcdef"}
    )  # checkbox omitted => False

    assert response.status_code == 302
    user.profile.refresh_from_db()
    assert user.profile.get_openai_api_key() == "sk-new-0123456789abcdef"
    assert user.profile.openai_integration_enabled is False


def test_api_never_exposes_users_openai_key(client, user, company):
    user.profile.set_openai_api_key("sk-super-secret")
    user.profile.save()
    client.force_login(user)

    for name, args in [
        ("company-list", []),
        ("company-detail", [company.id]),
        ("readiness-list", []),
        ("signal-feed", []),
    ]:
        assert "sk-super-secret" not in client.get(reverse(name, args=args)).content.decode()
