"""Per-user, per-scope throttling of the four spend-sensitive POST endpoints (design 5.3)."""

from unittest.mock import patch

import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

pytestmark = pytest.mark.django_db

LIMIT = 2


@pytest.fixture(autouse=True)
def tight_rates(monkeypatch):
    # DRF binds THROTTLE_RATES at import time, so override_settings would have no effect.
    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", {"ai_pipeline": f"{LIMIT}/hour", "ai_refresh": f"{LIMIT}/hour"}
    )


# name -> (scope, url builder, payload builder, task path)
ENDPOINTS = {
    "ingest": (
        "ai_pipeline",
        lambda c: reverse("company-ingest"),
        lambda n: {"url": f"https://new-{n}.example.com"},
        "apps.companies.views.run_company_pipeline.delay",
    ),
    "reprocess": (
        "ai_pipeline",
        lambda c: reverse("company-reprocess", args=[c.id]),
        lambda n: {},
        "apps.companies.views.run_company_pipeline.delay",
    ),
    "collect": (
        "ai_refresh",
        lambda c: reverse("company-signals-collect", args=[c.id]),
        lambda n: {},
        "apps.signals.views.collect_signals_for_company_task.delay",
    ),
    "track": (
        "ai_refresh",
        lambda c: reverse("company-competitors-track", args=[c.id]),
        lambda n: {},
        "apps.analysis.views.track_competitor_changes_for_company.delay",
    ),
}


def _post(client, name, company, n=0):
    _scope, url, payload, _task = ENDPOINTS[name]
    return client.post(url(company), payload(n), format="json")


@pytest.mark.parametrize("name", ENDPOINTS)
def test_view_returns_429_with_retry_after_once_over_limit_and_does_not_enqueue(auth_client, company, name):
    with patch(ENDPOINTS[name][3]) as delay:
        for n in range(LIMIT):
            assert _post(auth_client, name, company, n).status_code == 202
        enqueued = delay.call_count
        response = _post(auth_client, name, company, 99)

    assert response.status_code == 429
    assert "throttled" in response.json()["detail"].lower()
    assert int(response["Retry-After"]) > 0
    assert delay.call_count == enqueued  # nothing enqueued on the 429


@pytest.mark.parametrize("name", ENDPOINTS)
def test_unauthenticated_requests_are_rejected_and_not_counted(api_client, auth_client, company, name):
    with patch(ENDPOINTS[name][3]):
        for n in range(LIMIT + 3):
            assert _post(api_client, name, company, n).status_code in (401, 403)
        # the limit for the real user is untouched
        assert _post(auth_client, name, company, 0).status_code == 202


def test_users_are_throttled_independently(auth_client, company, other_user, make_company):
    other_company = make_company(other_user, url="https://other.example.com")
    other = APIClient()
    other.force_authenticate(other_user)
    with patch("apps.signals.views.collect_signals_for_company_task.delay"):
        for _ in range(LIMIT):
            assert _post(auth_client, "collect", company).status_code == 202
        assert _post(auth_client, "collect", company).status_code == 429
        assert _post(other, "collect", other_company).status_code == 202


@pytest.mark.parametrize(
    ("exhaust", "still_ok"),
    [("ingest", "collect"), ("collect", "ingest"), ("reprocess", "track"), ("track", "reprocess")],
)
def test_scopes_are_counted_separately(auth_client, company, exhaust, still_ok):
    with (
        patch(ENDPOINTS[exhaust][3]),
        patch(ENDPOINTS[still_ok][3]),
    ):
        for n in range(LIMIT):
            _post(auth_client, exhaust, company, n)
        assert _post(auth_client, exhaust, company, 50).status_code == 429
        assert _post(auth_client, still_ok, company, 51).status_code == 202


def test_endpoints_sharing_a_scope_share_the_budget(auth_client, company):
    with patch("apps.companies.views.run_company_pipeline.delay"):
        assert _post(auth_client, "ingest", company, 1).status_code == 202
        assert _post(auth_client, "reprocess", company).status_code == 202
        assert _post(auth_client, "ingest", company, 2).status_code == 429
        assert _post(auth_client, "reprocess", company).status_code == 429


@pytest.mark.parametrize("name", ["reprocess", "collect", "track"])
def test_foreign_company_is_404_and_counts_toward_the_limit(auth_client, foreign_company, name):
    with patch(ENDPOINTS[name][3]) as delay:
        assert _post(auth_client, name, foreign_company).status_code == 404
        assert _post(auth_client, name, foreign_company).status_code == 404
        assert _post(auth_client, name, foreign_company).status_code == 429
    delay.assert_not_called()


def test_read_endpoints_are_not_throttled(auth_client, company):
    for _ in range(LIMIT + 3):
        assert auth_client.get(reverse("company-list")).status_code == 200
        assert auth_client.get(reverse("company-signals", args=[company.id])).status_code == 200


def test_base_settings_define_default_rates_for_both_scopes():
    from django.conf import settings

    rates = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    assert {"ai_pipeline", "ai_refresh"} <= set(rates)
