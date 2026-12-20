"""Company services: URL normalisation and the intelligence pipeline orchestration."""
from unittest.mock import patch

import pytest

from apps.analysis.models import Competitor
from apps.companies import services
from apps.companies.models import Company
from apps.insights.models import BuyerReadinessScore, CompanyInsight
from apps.outreach.models import OutreachMessage

S = "apps.companies.services."


@pytest.mark.parametrize(
    "raw,expected",
    [("https://acme.com/", "https://acme.com"), ("  https://acme.com  ", "https://acme.com"), ("https://acme.com", "https://acme.com")],
)
def test_normalize_company_url(raw, expected):
    assert services.normalize_company_url(raw) == expected


@pytest.mark.parametrize(
    "url,expected",
    [("https://www.acme.com", "acme.com"), ("https://app.acme.io/path", "app.acme.io")],
)
def test_infer_company_name(url, expected):
    assert services.infer_company_name(url) == expected


@pytest.mark.django_db
def test_get_or_create_is_scoped_per_owner(user, other_user):
    mine, created_mine = services.get_or_create_company_from_url("https://acme.com/", user)
    again, created_again = services.get_or_create_company_from_url("https://acme.com", user)
    theirs, created_theirs = services.get_or_create_company_from_url("https://acme.com", other_user)

    assert created_mine and not created_again and created_theirs
    assert mine.id == again.id != theirs.id


# --------------------------------------------------------------------------- pipeline
SUMMARY = {"summary": "Acme sells anvils.", "target_audience": "Coyotes", "revenue_model": "SaaS", "strengths": ["Brand"]}
SALES = {"pain_points": ["Gravity"], "likely_objections": ["Price"], "budget_tier": "enterprise", "buying_signals": ["Hiring"]}
COMPETITORS = [{"name": "Beta Corp", "website": "https://beta.com", "reason": "Same buyers"}]
OUTREACH = [{"persona_type": "ceo", "message_type": "cold_email", "subject": "Hi", "body": "Hello"}]
PROFILE = {"name": "Acme Inc", "description": "Anvils for all", "industry": "saas", "tech_stack": ["react"]}


@pytest.fixture
def pipeline_mocks():
    with patch(S + "scrape_company_profile", return_value=PROFILE) as scrape, \
         patch(S + "generate_company_summary", return_value=SUMMARY) as summary, \
         patch(S + "generate_sales_insights", return_value=SALES) as sales, \
         patch(S + "detect_competitors", return_value=COMPETITORS) as competitors, \
         patch(S + "generate_outreach_messages", return_value=OUTREACH) as outreach, \
         patch(S + "collect_signals_for_company", return_value=0) as signals, \
         patch(S + "track_company_competitors", return_value={}) as track:
        yield {
            "scrape": scrape, "summary": summary, "sales": sales, "competitors": competitors,
            "outreach": outreach, "signals": signals, "track": track,
        }


@pytest.mark.django_db
def test_pipeline_persists_profile_insight_competitors_outreach_and_score(company, pipeline_mocks):
    services.run_company_intelligence_pipeline(company)

    company.refresh_from_db()
    assert (company.name, company.industry, company.tech_stack) == ("Acme Inc", "saas", ["react"])
    assert CompanyInsight.objects.get(company=company).summary == "Acme sells anvils."
    assert list(Competitor.objects.filter(company=company).values_list("name", flat=True)) == ["Beta Corp"]
    assert OutreachMessage.objects.filter(company=company).count() == 1
    assert BuyerReadinessScore.objects.filter(company=company).exists()
    pipeline_mocks["track"].assert_called_once_with(company)


@pytest.mark.django_db
def test_pipeline_survives_signal_and_tracking_failures(company, pipeline_mocks):
    pipeline_mocks["signals"].side_effect = RuntimeError("careers page down")
    pipeline_mocks["track"].side_effect = RuntimeError("competitor site down")

    services.run_company_intelligence_pipeline(company)

    assert CompanyInsight.objects.filter(company=company).exists()


@pytest.mark.django_db
def test_pipeline_propagates_scrape_failure(company, pipeline_mocks):
    pipeline_mocks["scrape"].side_effect = RuntimeError("DNS failure")

    with pytest.raises(RuntimeError):
        services.run_company_intelligence_pipeline(company)

    assert not CompanyInsight.objects.filter(company=company).exists()


@pytest.mark.django_db
def test_pipeline_uses_owners_api_key_when_openai_enabled(company, pipeline_mocks):
    company.owner.profile.openai_api_key = "sk-user"
    company.owner.profile.save()

    services.run_company_intelligence_pipeline(company)

    args, kwargs = pipeline_mocks["summary"].call_args
    assert args[3] == "sk-user" and kwargs["allow_openai"] is True


@pytest.mark.django_db
def test_pipeline_skips_openai_and_key_when_integration_disabled(company, pipeline_mocks):
    profile = company.owner.profile
    profile.openai_api_key = "sk-user"
    profile.openai_integration_enabled = False
    profile.save()

    services.run_company_intelligence_pipeline(company)

    for name in ("summary", "sales", "competitors", "outreach"):
        args, kwargs = pipeline_mocks[name].call_args
        assert "sk-user" not in args
        assert kwargs["allow_openai"] is False


@pytest.mark.django_db
def test_rerunning_pipeline_replaces_rather_than_duplicates(company, pipeline_mocks):
    services.run_company_intelligence_pipeline(company)
    services.run_company_intelligence_pipeline(company)

    assert Competitor.objects.filter(company=company).count() == 1
    assert OutreachMessage.objects.filter(company=company).count() == 1
    assert CompanyInsight.objects.filter(company=company).count() == 1


@pytest.mark.django_db
def test_resolve_key_handles_company_without_owner(make_company, user):
    orphan = Company.objects.create(owner=None, name="x", url="https://x.com")
    assert services._resolve_openai_api_key_for_company(orphan) == ""
    assert services._is_openai_enabled_for_company(orphan) is True
