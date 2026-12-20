import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.companies.models import Company


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests must never reach a real website or AI provider."""

    def refuse(*args, **kwargs):
        raise AssertionError("network access in a test")

    monkeypatch.setattr("requests.sessions.Session.request", refuse)
    monkeypatch.setattr("apps.common.services.ai._openai_client", lambda *a, **k: None)
    monkeypatch.setattr("apps.common.services.ai._fallback_client", lambda: None)


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user("owner", password="pw")


@pytest.fixture
def api(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def company(user):
    return Company.objects.create(owner=user, name="Acme", url="https://acme.test")
