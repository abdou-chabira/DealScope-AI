"""Insights & readiness API: isolation, filters and trend labels."""

import pytest
from django.urls import reverse

from apps.insights.models import BuyerReadinessScore, CompanyInsight
from apps.insights.tasks import recalculate_buyer_readiness_scores_daily

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "name,args", [("insight-list", []), ("readiness-list", []), ("company-insight", [1]), ("company-readiness", [1])]
)
def test_requires_authentication(api_client, name, args):
    assert api_client.get(reverse(name, args=args)).status_code in (401, 403)


def test_insight_list_and_detail_are_tenant_scoped(auth_client, company, foreign_company):
    CompanyInsight.objects.create(company=company, summary="mine")
    CompanyInsight.objects.create(company=foreign_company, summary="theirs")

    listing = auth_client.get(reverse("insight-list")).json()
    assert [i["summary"] for i in listing] == ["mine"]

    assert auth_client.get(reverse("company-insight", args=[company.id])).status_code == 200
    assert auth_client.get(reverse("company-insight", args=[foreign_company.id])).status_code == 404


def test_readiness_detail_is_tenant_scoped(auth_client, company, foreign_company):
    BuyerReadinessScore.objects.create(company=company, score=50)
    BuyerReadinessScore.objects.create(company=foreign_company, score=99)

    assert auth_client.get(reverse("company-readiness", args=[company.id])).json()["score"] == 50
    assert auth_client.get(reverse("company-readiness", args=[foreign_company.id])).status_code == 404


def test_readiness_list_filters(auth_client, user, make_company, foreign_company):
    for url, score, band in [
        ("https://a.com", 90, "hot"),
        ("https://b.com", 65, "warm"),
        ("https://c.com", 10, "park"),
    ]:
        BuyerReadinessScore.objects.create(company=make_company(user, url=url), score=score, readiness_band=band)
    BuyerReadinessScore.objects.create(company=foreign_company, score=95, readiness_band="hot")

    def scores(**params):
        return [r["score"] for r in auth_client.get(reverse("readiness-list"), params).json()]

    assert scores() == [90, 65, 10]
    assert scores(min_score=60) == [90, 65]
    assert scores(max_score=70) == [65, 10]
    assert scores(readiness_band="hot") == [90]
    assert scores(min_score="-1") == [90, 65, 10]  # non-digit ignored


@pytest.mark.parametrize("delta,label", [(None, "unknown"), (5, "up"), (-3, "down"), (0, "flat")])
def test_trend_labels(auth_client, company, delta, label):
    BuyerReadinessScore.objects.create(company=company, score=40, daily_delta=delta, weekly_delta=delta)

    body = auth_client.get(reverse("company-readiness", args=[company.id])).json()

    assert body["daily_trend_label"] == label
    assert body["weekly_trend_label"] == label


def test_daily_recalculation_task_scores_every_company(company, foreign_company):
    result = recalculate_buyer_readiness_scores_daily()

    assert result == {"processed": 2}
    assert BuyerReadinessScore.objects.count() == 2
