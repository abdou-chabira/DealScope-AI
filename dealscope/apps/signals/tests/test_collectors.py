"""Signal collectors with the scraper and AI boundaries mocked."""

from unittest.mock import patch

import pytest

from apps.signals import collectors
from apps.signals.models import Signal

pytestmark = pytest.mark.django_db

FETCH = "apps.common.services.scraper.fetch_html"
HOME = '<html><body><a href="/careers">Careers</a><p>We build things</p></body></html>'


def pages(mapping):
    """side_effect for fetch_html: return HTML by URL, None for unknown pages."""
    return lambda url, *a, **k: mapping.get(url)


# --------------------------------------------------------------------------- jobs
def test_jobs_collector_detects_hiring_roles(company):
    careers = "<html><body>Open roles: Account Executive, Senior Engineer, Growth Marketer</body></html>"
    with patch(FETCH, side_effect=pages({company.url: HOME, "https://example.com/careers": careers})):
        [signal] = collectors.JobPostingsCollector().collect(company)

    assert signal["kind"] == Signal.Kind.HIRING
    assert signal["url"] == "https://example.com/careers"
    assert set(signal["payload"]["roles"]) >= {"account executive", "engineer", "growth"}
    assert signal["weight"] == min(3 + len(signal["payload"]["roles"]), 9)


@pytest.mark.parametrize(
    "mapping",
    [
        {},  # homepage unreachable
        {"https://example.com": "<html><a href='/about'>About</a></html>"},  # no careers link
        {"https://example.com": HOME},  # careers page unreachable
        {"https://example.com": HOME, "https://example.com/careers": "<p>Join our cafe team</p>"},  # no matching roles
    ],
)
def test_jobs_collector_returns_nothing_when_evidence_missing(company, mapping):
    with patch(FETCH, side_effect=pages(mapping)):
        assert collectors.JobPostingsCollector().collect(company) == []


def test_jobs_collector_weight_is_capped(company):
    careers = "<p>" + " ".join(collectors.HIRING_ROLE_KEYWORDS) + "</p>"
    with patch(FETCH, side_effect=pages({company.url: HOME, "https://example.com/careers": careers})):
        [signal] = collectors.JobPostingsCollector().collect(company)
    assert signal["weight"] == 9


# --------------------------------------------------------------------------- tech
def test_tech_collector_reports_only_newly_adopted_tech(company):
    company.tech_stack = ["react"]
    company.save()
    html = "<script src='https://cdn.shopify.com/x.js'></script><div id='react-root'>react</div>"

    with patch(FETCH, return_value=html):
        [signal] = collectors.TechChangeCollector().collect(company)

    assert signal["kind"] == Signal.Kind.TECH_ADOPTION
    assert signal["payload"] == {"new_tech": ["shopify"]}


def test_tech_collector_silent_when_stack_unchanged(company):
    company.tech_stack = ["react"]
    company.save()
    with patch(FETCH, return_value="<div>react</div>"):
        assert collectors.TechChangeCollector().collect(company) == []


# --------------------------------------------------------------------------- news / AI
def test_news_collector_normalises_llm_output(company):
    llm_output = [
        {"kind": "FUNDING", "title": " Raised $20M ", "description": " Series B ", "weight": 50},
        {"kind": "made-up-kind", "title": "Opened Berlin office", "weight": "abc"},
        {"kind": "hiring", "title": "   "},  # dropped: empty title
        {"kind": "expansion", "title": "x" * 400, "weight": 0},
    ]
    with patch(FETCH, return_value=HOME), patch.object(collectors, "extract_intent_signals", return_value=llm_output):
        results = collectors.NewsFundingCollector().collect(company)

    assert [(r["kind"], r["weight"]) for r in results] == [("funding", 10), ("other", 3), ("expansion", 1)]
    assert results[0]["title"] == "Raised $20M" and results[0]["description"] == "Series B"
    assert len(results[2]["title"]) == 255
    assert all(r["source"] == Signal.Source.NEWS for r in results)


def test_news_collector_respects_disabled_openai(company):
    profile = company.owner.profile
    profile.set_openai_api_key("sk-user")
    profile.openai_integration_enabled = False
    profile.save()

    with (
        patch(FETCH, return_value=HOME),
        patch.object(collectors, "extract_intent_signals", return_value=[]) as extract,
    ):
        collectors.NewsFundingCollector().collect(company)

    assert extract.call_args.kwargs == {"api_key": "", "allow_openai": False}


def test_safe_collect_swallows_errors(company):
    class Broken(collectors.BaseSignalCollector):
        def collect(self, company):
            raise ValueError("boom")

    assert Broken()._safe_collect(company) == []
