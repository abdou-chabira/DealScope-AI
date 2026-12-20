from datetime import timedelta
from typing import Any

from django.utils import timezone

from apps.companies.models import Company
from apps.signals.services import summarize_recent_signals

from .models import BuyerReadinessDailyScore, BuyerReadinessScore, CompanyInsight


def upsert_company_insight(
    company: Company,
    summary_data: dict[str, Any],
    sales_data: dict[str, Any],
) -> CompanyInsight:
    insight, _ = CompanyInsight.objects.get_or_create(company=company)
    insight.summary = summary_data.get("summary", "")
    insight.target_audience = summary_data.get("target_audience", "")
    insight.revenue_model = summary_data.get("revenue_model", "")
    insight.strengths = summary_data.get("strengths", [])
    insight.pain_points = sales_data.get("pain_points", [])
    insight.likely_objections = sales_data.get("likely_objections", [])
    insight.budget_tier = sales_data.get("budget_tier", "")
    insight.buying_signals = sales_data.get("buying_signals", [])
    insight.save()
    return insight


def _clamp_score(value: float) -> int:
    return max(0, min(100, int(round(value))))


def _classify_readiness_band(score: int) -> str:
    if score >= 80:
        return BuyerReadinessScore.ReadinessBand.HOT
    if score >= 60:
        return BuyerReadinessScore.ReadinessBand.WARM
    if score >= 40:
        return BuyerReadinessScore.ReadinessBand.NURTURE
    return BuyerReadinessScore.ReadinessBand.PARK


def _build_explanation(
    fit_score: int,
    intent_score: int,
    change_score: int,
    pain_score: int,
    score: int,
    insight: CompanyInsight | None,
) -> str:
    buying_signals_count = len(insight.buying_signals or []) if insight else 0
    pain_points_count = len(insight.pain_points or []) if insight else 0
    return (
        f"Readiness score is {score}/100. "
        f"Fit={fit_score}, Intent={intent_score}, Change={change_score}, Pain={pain_score}. "
        f"Detected {buying_signals_count} buying signals and {pain_points_count} pain points."
    )


def upsert_buyer_readiness_score(company: Company, insight: CompanyInsight | None = None) -> BuyerReadinessScore:
    insight = insight or getattr(company, "insight", None)
    tech_stack = company.tech_stack or []
    has_description = bool(company.description)
    has_industry = bool(company.industry)

    fit_score = _clamp_score((35 if has_industry else 0) + (30 if has_description else 0) + min(len(tech_stack), 7) * 5)

    # Live buyer-intent signals (hiring, funding, tech adoption, ...) collected
    # over time boost the intent and change dimensions on top of static profile data.
    signal_summary = summarize_recent_signals(company)

    buying_signals = (insight.buying_signals if insight else []) or []
    budget_tier = (insight.budget_tier if insight else "") or ""
    base_intent = min(len(buying_signals), 6) * 14 + (16 if budget_tier else 0)
    intent_score = _clamp_score(base_intent + signal_summary["intent_boost"])

    strengths = (insight.strengths if insight else []) or []
    likely_objections = (insight.likely_objections if insight else []) or []
    base_change = min(len(strengths), 5) * 12 + min(len(likely_objections), 4) * 10
    change_score = _clamp_score(base_change + signal_summary["change_boost"])

    pain_points = (insight.pain_points if insight else []) or []
    pain_score = _clamp_score(min(len(pain_points), 6) * 15)

    weighted_score = _clamp_score(
        (0.25 * fit_score) + (0.30 * intent_score) + (0.30 * change_score) + (0.15 * pain_score)
    )
    readiness_band = _classify_readiness_band(weighted_score)

    today = timezone.now().date()
    previous_snapshot = (
        BuyerReadinessDailyScore.objects.filter(company=company, date__lt=today).order_by("-date").first()
    )
    week_anchor = today - timedelta(days=7)
    week_snapshot = (
        BuyerReadinessDailyScore.objects.filter(company=company, date__lte=week_anchor).order_by("-date").first()
    )
    daily_delta = weighted_score - previous_snapshot.score if previous_snapshot else None
    weekly_delta = weighted_score - week_snapshot.score if week_snapshot else None

    factors = {
        "fit": {
            "has_industry": has_industry,
            "has_description": has_description,
            "tech_stack_count": len(tech_stack),
        },
        "intent": {
            "buying_signals_count": len(buying_signals),
            "has_budget_tier": bool(budget_tier),
        },
        "change": {
            "strengths_count": len(strengths),
            "likely_objections_count": len(likely_objections),
        },
        "pain": {
            "pain_points_count": len(pain_points),
        },
        "signals": signal_summary,
        "weights": {
            "fit": 0.25,
            "intent": 0.30,
            "change": 0.30,
            "pain": 0.15,
        },
    }
    explanation = _build_explanation(fit_score, intent_score, change_score, pain_score, weighted_score, insight)

    readiness, _ = BuyerReadinessScore.objects.update_or_create(
        company=company,
        defaults={
            "score": weighted_score,
            "fit_score": fit_score,
            "intent_score": intent_score,
            "change_score": change_score,
            "pain_score": pain_score,
            "daily_delta": daily_delta,
            "weekly_delta": weekly_delta,
            "readiness_band": readiness_band,
            "factors": factors,
            "explanation": explanation,
        },
    )
    BuyerReadinessDailyScore.objects.update_or_create(
        company=company,
        date=today,
        defaults={"score": weighted_score},
    )
    return readiness
