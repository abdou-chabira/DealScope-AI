"""Competitor API: tenant isolation on every endpoint, ordering, on-demand tracking."""

from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.analysis.models import Competitor, CompetitorChange, CompetitorSnapshot

pytestmark = pytest.mark.django_db

DELAY = "apps.analysis.views.track_competitor_changes_for_company.delay"


@pytest.fixture
def foreign_competitor(foreign_company):
    rival = Competitor.objects.create(company=foreign_company, name="Hidden", website="https://hidden.com")
    CompetitorSnapshot.objects.create(competitor=rival, headline="secret", content_hash="x")
    CompetitorChange.objects.create(competitor=rival, change_type="headline", summary="secret change")
    return rival


def test_competitors_are_listed_by_name_for_owner_only(
    auth_client, company, competitor, foreign_company, foreign_competitor
):
    Competitor.objects.create(company=company, name="Alpha")

    mine = auth_client.get(reverse("company-competitors", args=[company.id])).json()
    theirs = auth_client.get(reverse("company-competitors", args=[foreign_company.id])).json()

    assert [c["name"] for c in mine] == ["Alpha", "Rival"]
    assert theirs == []


def test_competitor_changes_are_tenant_scoped(auth_client, company, competitor, foreign_company, foreign_competitor):
    CompetitorChange.objects.create(competitor=competitor, change_type="pricing", summary="Price up")

    mine = auth_client.get(reverse("company-competitor-changes", args=[company.id])).json()
    theirs = auth_client.get(reverse("company-competitor-changes", args=[foreign_company.id])).json()

    assert [c["summary"] for c in mine] == ["Price up"]
    assert mine[0]["competitor_name"] == "Rival"
    assert theirs == []


def test_snapshots_are_tenant_scoped(auth_client, competitor, foreign_competitor):
    CompetitorSnapshot.objects.create(competitor=competitor, headline="mine", content_hash="y")

    assert [s["headline"] for s in auth_client.get(reverse("competitor-snapshots", args=[competitor.id])).json()] == [
        "mine"
    ]
    assert auth_client.get(reverse("competitor-snapshots", args=[foreign_competitor.id])).json() == []


def test_track_enqueues_for_own_company(auth_client, company):
    with patch(DELAY) as delay:
        response = auth_client.post(reverse("company-competitors-track", args=[company.id]))

    assert response.status_code == 202
    delay.assert_called_once_with(company.id)


def test_track_returns_404_for_other_users_company(auth_client, foreign_company):
    with patch(DELAY) as delay:
        response = auth_client.post(reverse("company-competitors-track", args=[foreign_company.id]))

    assert response.status_code == 404
    delay.assert_not_called()


@pytest.mark.parametrize(
    "name,method",
    [
        ("company-competitors", "get"),
        ("company-competitor-changes", "get"),
        ("competitor-snapshots", "get"),
        ("company-competitors-track", "post"),
    ],
)
def test_requires_authentication(api_client, name, method):
    assert getattr(api_client, method)(reverse(name, args=[1])).status_code in (401, 403)
