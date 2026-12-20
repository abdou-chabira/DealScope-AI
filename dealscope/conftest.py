"""Shared pytest fixtures for DealScope. Add reusable fixtures here."""

import ipaddress
from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.parse import urlsplit

import httpx
import pytest
import requests
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.analysis.models import Competitor
from apps.companies.models import Company


# --------------------------------------------------------------------------- network guard
@pytest.fixture(autouse=True)
def _block_network(monkeypatch, request):
    """Fail loudly if any test reaches a real HTTP endpoint (requests or httpx/OpenAI).

    `@pytest.mark.allow_local_network` opts a test out for loopback destinations only.
    """
    real_send = requests.adapters.HTTPAdapter.send

    def _refuse(*args, **kwargs):
        raise RuntimeError("Network access is disabled in tests — mock the boundary instead.")

    def _loopback_only(self, req, *args, **kwargs):
        try:
            allowed = ipaddress.ip_address(urlsplit(req.url).hostname or "").is_loopback
        except ValueError:
            allowed = False
        if not allowed:
            raise RuntimeError(f"Only loopback is reachable in allow_local_network tests, not {req.url}")
        return real_send(self, req, *args, **kwargs)

    allow_local = request.node.get_closest_marker("allow_local_network") is not None
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", _loopback_only if allow_local else _refuse)
    monkeypatch.setattr(httpx.Client, "send", _refuse)


@pytest.fixture(autouse=True)
def _clear_cache():
    """Throttle counters live in the cache; isolate them per test."""
    cache.clear()


# --------------------------------------------------------------------------- users & clients
@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(username="alice", password="pw-alice-123")


@pytest.fixture
def other_user(db):
    return get_user_model().objects.create_user(username="mallory", password="pw-mallory-123")


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


# --------------------------------------------------------------------------- domain objects
@pytest.fixture
def make_company(db):
    def _make(owner, url="https://example.com", **overrides):
        defaults = {
            "name": url.split("//")[-1],
            "status": Company.ProcessingStatus.COMPLETED,
        }
        defaults.update(overrides)
        return Company.objects.create(owner=owner, url=url, **defaults)

    return _make


@pytest.fixture
def company(user, make_company):
    return make_company(user)


@pytest.fixture
def foreign_company(other_user, make_company):
    """A company owned by another tenant — must never be visible to `user`."""
    return make_company(other_user, url="https://secret.io")


@pytest.fixture
def competitor(company):
    return Competitor.objects.create(company=company, name="Rival", website="https://rival.com", reason="Same market")


# --------------------------------------------------------------------------- LLM helpers
@pytest.fixture
def fake_llm_client():
    """Build a fake OpenAI client whose `responses.create` returns the given text(s)."""

    def _make(*outputs):
        client = MagicMock()
        responses = [out if isinstance(out, Exception) else SimpleNamespace(output_text=out) for out in outputs]
        client.responses.create.side_effect = responses
        return client

    return _make
