from datetime import timedelta

import pytest
from django.utils import timezone

from apps.insights.models import BuyerReadinessDailyScore, CompanyInsight
from apps.insights.services import _classify_readiness_band, upsert_buyer_readiness_score
from apps.signals.models import Signal


@pytest.mark.parametrize(
    "score, band",
    [(100, "hot"), (80, "hot"), (79, "warm"), (60, "warm"), (59, "nurture"), (40, "nurture"), (39, "park")],
)
def test_band_limits(score, band):
    assert _classify_readiness_band(score) == band


def test_empty_profile_scores_zero(company):
    readiness = upsert_buyer_readiness_score(company)
    assert (readiness.score, readiness.readiness_band) == (0, "park")


def test_score_is_the_weighted_sum_of_its_parts(company):
    company.industry, company.description = "saas", "Workflow software"
    company.tech_stack = ["react", "hubspot"]
    insight = CompanyInsight.objects.create(
        company=company, buying_signals=["a", "b"], budget_tier="mid",
        strengths=["a"], likely_objections=["b"], pain_points=["a", "b"],
    )
    readiness = upsert_buyer_readiness_score(company, insight)
    parts = (readiness.fit_score, readiness.intent_score, readiness.change_score, readiness.pain_score)
    assert parts == (75, 44, 22, 30)
    assert readiness.score == round(0.25 * 75 + 0.30 * 44 + 0.30 * 22 + 0.15 * 30)


def test_recent_signals_raise_intent_up_to_a_cap(company):
    for i in range(5):
        Signal.objects.create(company=company, source="news", kind="funding", title=f"Round {i}", weight=10)
    assert upsert_buyer_readiness_score(company).intent_score == 30


def test_old_signals_no_longer_count(company):
    signal = Signal.objects.create(company=company, source="jobs", kind="hiring", title="Hiring", weight=5)
    Signal.objects.filter(pk=signal.pk).update(detected_at=timezone.now() - timedelta(days=31))
    assert upsert_buyer_readiness_score(company).intent_score == 0


def test_deltas_compare_with_earlier_days(company):
    today = timezone.now().date()
    BuyerReadinessDailyScore.objects.create(company=company, date=today - timedelta(days=1), score=10)
    BuyerReadinessDailyScore.objects.create(company=company, date=today - timedelta(days=8), score=25)
    readiness = upsert_buyer_readiness_score(company)
    assert (readiness.daily_delta, readiness.weekly_delta) == (-10, -25)
