"""Signals API and tasks: isolation, filters, on-demand collection."""

from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.insights.models import BuyerReadinessScore
from apps.signals.models import Signal
from apps.signals.tasks import collect_signals_for_all_companies, collect_signals_for_company_task

pytestmark = pytest.mark.django_db


@pytest.fixture
def signals(company, foreign_company):
    Signal.objects.create(company=company, source="jobs", kind="hiring", title="Hiring AEs")
    Signal.objects.create(company=company, source="news", kind="funding", title="Raised B")
    Signal.objects.create(company=foreign_company, source="news", kind="funding", title="Secret raise")


def titles(response):
    return sorted(s["title"] for s in response.json())


def test_feed_requires_authentication(api_client):
    assert api_client.get(reverse("signal-feed")).status_code in (401, 403)


def test_feed_is_tenant_scoped(auth_client, signals):
    assert titles(auth_client.get(reverse("signal-feed"))) == ["Hiring AEs", "Raised B"]


@pytest.mark.parametrize(
    "params,expected",
    [({"source": "JOBS"}, ["Hiring AEs"]), ({"kind": "funding"}, ["Raised B"]), ({"kind": "nope"}, [])],
)
def test_feed_filters(auth_client, signals, params, expected):
    assert titles(auth_client.get(reverse("signal-feed"), params)) == expected


def test_feed_includes_display_fields(auth_client, signals, company):
    row = auth_client.get(reverse("signal-feed"), {"kind": "hiring"}).json()[0]
    assert row["company_name"] == company.name
    assert row["kind_display"] == "Hiring"
    assert row["source_display"] == "Job Postings"


def test_company_signals_hide_other_tenants(auth_client, signals, company, foreign_company):
    assert titles(auth_client.get(reverse("company-signals", args=[company.id]))) == ["Hiring AEs", "Raised B"]
    assert auth_client.get(reverse("company-signals", args=[foreign_company.id])).json() == []


def test_collect_enqueues_for_own_company(auth_client, company):
    with patch("apps.signals.views.collect_signals_for_company_task.delay") as delay:
        response = auth_client.post(reverse("company-signals-collect", args=[company.id]))

    assert response.status_code == 202
    assert response.json()["company_id"] == company.id
    delay.assert_called_once_with(company.id)


def test_collect_returns_404_for_other_users_company(auth_client, foreign_company):
    with patch("apps.signals.views.collect_signals_for_company_task.delay") as delay:
        response = auth_client.post(reverse("company-signals-collect", args=[foreign_company.id]))

    assert response.status_code == 404
    delay.assert_not_called()


def test_company_task_collects_then_rescores(company):
    with patch("apps.signals.tasks.collect_signals_for_company", return_value=2):
        result = collect_signals_for_company_task(company.id)

    assert result == {"company_id": company.id, "created": 2}
    assert BuyerReadinessScore.objects.filter(company=company).exists()


def test_nightly_task_fans_out_one_task_per_company(company, foreign_company):
    with patch("apps.signals.tasks.collect_signals_for_company_task.delay") as delay:
        result = collect_signals_for_all_companies()

    assert result == {"queued": 2}
    assert {call.args[0] for call in delay.call_args_list} == {company.id, foreign_company.id}


def test_company_task_tolerates_deleted_company(company):
    company_id = company.id
    company.delete()

    with patch("apps.signals.tasks.collect_signals_for_company") as collect:
        result = collect_signals_for_company_task(company_id)

    assert result == {"company_id": company_id, "created": 0}
    collect.assert_not_called()
