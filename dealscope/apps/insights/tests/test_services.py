"""Buyer-readiness scoring: dimensions, weighting, bands, deltas and signal boosts."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.insights import services
from apps.insights.models import BuyerReadinessDailyScore, BuyerReadinessScore, CompanyInsight
from apps.signals.models import Signal

Band = BuyerReadinessScore.ReadinessBand


@pytest.mark.parametrize("value,expected", [(-5, 0), (0, 0), (49.5, 50), (100, 100), (250, 100)])
def test_clamp_score(value, expected):
    assert services._clamp_score(value) == expected


@pytest.mark.parametrize(
    "score,band",
    [
        (100, Band.HOT),
        (80, Band.HOT),
        (79, Band.WARM),
        (60, Band.WARM),
        (59, Band.NURTURE),
        (40, Band.NURTURE),
        (39, Band.PARK),
        (0, Band.PARK),
    ],
)
def test_band_thresholds(score, band):
    assert services._classify_readiness_band(score) == band


@pytest.mark.django_db
def test_empty_company_scores_zero_and_is_parked(company):
    readiness = services.upsert_buyer_readiness_score(company)

    assert readiness.score == 0
    assert readiness.readiness_band == Band.PARK
    assert readiness.daily_delta is None and readiness.weekly_delta is None
    assert set(readiness.factors) == {"fit", "intent", "change", "pain", "signals", "weights"}


@pytest.fixture
def rich_company(company):
    company.industry = "saas"
    company.description = "Workflow automation"
    company.tech_stack = ["react", "hubspot", "segment", "a", "b", "c", "d", "e"]  # >7 is capped
    company.save()
    CompanyInsight.objects.create(
        company=company,
        strengths=["s"] * 9,
        likely_objections=["o"] * 9,
        pain_points=["p"] * 9,
        buying_signals=["b"] * 9,
        budget_tier="enterprise",
    )
    return company


@pytest.mark.django_db
def test_dimension_scores_are_capped_and_weighted(rich_company):
    readiness = services.upsert_buyer_readiness_score(rich_company)

    # fit 35+30+7*5, intent 6*14+16, change 5*12+4*10, pain 6*15
    assert (readiness.fit_score, readiness.intent_score, readiness.change_score, readiness.pain_score) == (
        100,
        100,
        100,
        90,
    )
    expected = round(0.25 * 100 + 0.30 * 100 + 0.30 * 100 + 0.15 * 90)
    assert readiness.score == expected
    assert readiness.readiness_band == Band.HOT
    assert f"{readiness.score}/100" in readiness.explanation


@pytest.mark.django_db
def test_partial_profile_scores_only_present_dimensions(company):
    company.industry = "fintech"
    company.save()

    readiness = services.upsert_buyer_readiness_score(company)

    assert readiness.fit_score == 35
    assert readiness.score == round(0.25 * 35)
    assert readiness.factors["fit"]["has_industry"] is True


@pytest.mark.django_db
def test_recent_signals_boost_intent_and_change(company):
    Signal.objects.create(company=company, source="jobs", kind="hiring", title="Hiring AEs", weight=5)
    Signal.objects.create(company=company, source="tech", kind="tech_adoption", title="Adopted Segment", weight=4)

    readiness = services.upsert_buyer_readiness_score(company)

    assert readiness.intent_score == 10  # 5 * BOOST_PER_WEIGHT
    assert readiness.change_score == 8
    assert readiness.factors["signals"]["recent_count"] == 2


@pytest.mark.django_db
def test_daily_and_weekly_deltas_compare_with_prior_snapshots(rich_company):
    today = timezone.now().date()
    BuyerReadinessDailyScore.objects.create(company=rich_company, date=today - timedelta(days=1), score=90)
    BuyerReadinessDailyScore.objects.create(company=rich_company, date=today - timedelta(days=8), score=50)

    readiness = services.upsert_buyer_readiness_score(rich_company)

    assert readiness.daily_delta == readiness.score - 90
    assert readiness.weekly_delta == readiness.score - 50


@pytest.mark.django_db
def test_weekly_delta_is_none_without_a_week_old_snapshot(company):
    today = timezone.now().date()
    BuyerReadinessDailyScore.objects.create(company=company, date=today - timedelta(days=3), score=10)

    readiness = services.upsert_buyer_readiness_score(company)

    assert readiness.daily_delta == -10
    assert readiness.weekly_delta is None


@pytest.mark.django_db
def test_rescoring_same_day_keeps_one_daily_row_and_one_score(company):
    services.upsert_buyer_readiness_score(company)
    services.upsert_buyer_readiness_score(company)

    assert BuyerReadinessScore.objects.filter(company=company).count() == 1
    assert BuyerReadinessDailyScore.objects.filter(company=company).count() == 1


@pytest.mark.django_db
def test_same_day_rescore_does_not_compare_against_itself(company):
    services.upsert_buyer_readiness_score(company)
    company.industry = "saas"
    company.save()

    readiness = services.upsert_buyer_readiness_score(company)

    assert readiness.daily_delta is None


@pytest.mark.django_db
def test_upsert_company_insight_overwrites_fields(company):
    services.upsert_company_insight(company, {"summary": "v1"}, {"pain_points": ["a"]})
    insight = services.upsert_company_insight(company, {"summary": "v2", "strengths": ["x"]}, {"budget_tier": "smb"})

    assert CompanyInsight.objects.filter(company=company).count() == 1
    assert (insight.summary, insight.strengths, insight.pain_points, insight.budget_tier) == ("v2", ["x"], [], "smb")


@pytest.mark.django_db
def test_mid_range_score_is_the_weighted_sum_of_its_parts(company):
    company.industry, company.description = "saas", "Workflow software"
    company.tech_stack = ["react", "hubspot"]
    insight = CompanyInsight.objects.create(
        company=company,
        buying_signals=["a", "b"],
        budget_tier="mid",
        strengths=["a"],
        likely_objections=["b"],
        pain_points=["a", "b"],
    )

    readiness = services.upsert_buyer_readiness_score(company, insight)

    parts = (readiness.fit_score, readiness.intent_score, readiness.change_score, readiness.pain_score)
    assert parts == (75, 44, 22, 30)
    assert readiness.score == round(0.25 * 75 + 0.30 * 44 + 0.30 * 22 + 0.15 * 30)
    assert (readiness.score, readiness.readiness_band) == (43, Band.NURTURE)


@pytest.mark.django_db
def test_signal_boost_to_intent_is_capped(company):
    for i in range(5):
        Signal.objects.create(company=company, source="news", kind="funding", title=f"Round {i}", weight=10)

    assert services.upsert_buyer_readiness_score(company).intent_score == 30


@pytest.mark.django_db
def test_signals_older_than_the_window_do_not_move_the_score(company):
    signal = Signal.objects.create(company=company, source="jobs", kind="hiring", title="Hiring", weight=5)
    Signal.objects.filter(pk=signal.pk).update(detected_at=timezone.now() - timedelta(days=31))

    assert services.upsert_buyer_readiness_score(company).intent_score == 0
