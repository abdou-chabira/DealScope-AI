"""Pipeline, competitor tracker and news collector all use the shared resolver (design 5.2)."""

from unittest.mock import patch

import pytest

from apps.analysis import services as analysis_services
from apps.analysis.models import Competitor
from apps.signals import collectors

pytestmark = pytest.mark.django_db

HOME = "<html><body>Acme</body></html>"


def _owner_profile(company, *, key="sk-user-0123456789abcdef", enabled=True):
    profile = company.owner.profile
    profile.set_openai_api_key(key)
    profile.openai_integration_enabled = enabled
    profile.save()
    return profile


@pytest.mark.parametrize(("enabled", "expected"), [(True, ("sk-user-0123456789abcdef", True)), (False, ("", False))])
def test_competitor_tracker_passes_resolved_credentials(company, enabled, expected):
    _owner_profile(company, enabled=enabled)
    Competitor.objects.create(company=company, name="Rival", website="https://rival.com")

    with patch.object(analysis_services, "track_competitor", return_value={"tracked": True, "changes": 0}) as track:
        analysis_services.track_company_competitors(company)

    assert (track.call_args.kwargs["api_key"], track.call_args.kwargs["allow_openai"]) == expected


@pytest.mark.parametrize(("enabled", "expected"), [(True, ("sk-user-0123456789abcdef", True)), (False, ("", False))])
def test_news_collector_passes_resolved_credentials(company, enabled, expected):
    _owner_profile(company, enabled=enabled)
    with (
        patch.object(collectors.scraper, "fetch_html", return_value=HOME),
        patch.object(collectors, "extract_intent_signals", return_value=[]) as extract,
    ):
        collectors.NewsFundingCollector().collect(company)

    assert (extract.call_args.kwargs["api_key"], extract.call_args.kwargs["allow_openai"]) == expected


@pytest.mark.parametrize(("enabled", "expected"), [(True, ("sk-user-0123456789abcdef", True)), (False, ("", False))])
def test_pipeline_passes_resolved_credentials_to_every_ai_step(company, enabled, expected):
    from apps.companies import services

    _owner_profile(company, enabled=enabled)
    profile = {"name": "Acme", "description": "d", "industry": "saas", "tech_stack": []}
    summary = {"summary": "s", "pain_points": [], "buying_signals": [], "strategic_priorities": []}
    with (
        patch.object(services, "scrape_company_profile", return_value=profile),
        patch.object(services, "generate_company_summary", return_value=summary) as s1,
        patch.object(services, "generate_sales_insights", return_value={}) as s2,
        patch.object(services, "detect_competitors", return_value=[]) as s3,
        patch.object(services, "generate_outreach_messages", return_value=[]) as s4,
        patch.object(services, "collect_signals_for_company"),
        patch.object(services, "track_company_competitors"),
        patch.object(services, "upsert_company_insight"),
        patch.object(services, "replace_company_competitors"),
        patch.object(services, "replace_outreach_messages"),
        patch.object(services, "upsert_buyer_readiness_score"),
    ):
        services.run_company_intelligence_pipeline(company)

    for mock in (s1, s2, s3, s4):
        args, kwargs = mock.call_args
        assert (expected[0] in args) if expected[0] else ("sk-user-0123456789abcdef" not in args)
        assert kwargs["allow_openai"] is expected[1]


def test_old_private_resolvers_are_gone():
    from apps.companies import services

    assert not hasattr(services, "_resolve_openai_api_key_for_company")
    assert not hasattr(services, "_is_openai_enabled_for_company")
    assert not hasattr(analysis_services, "_resolve_ai_credentials")
    assert not hasattr(collectors, "_resolve_ai_credentials")
