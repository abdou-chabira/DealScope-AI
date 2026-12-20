"""End to end: hostile page -> ingest -> pipeline (AI fallbacks, fetch layer mocked) -> API JSON and dashboard HTML."""

import re
from unittest.mock import patch

import pytest
import requests
from django.urls import reverse

from apps.analysis.models import Competitor
from apps.common.services.safe_fetch import FetchResult
from apps.companies.models import MSG_FETCH_FAILED, Company
from apps.companies.tasks import run_company_pipeline
from apps.outreach.models import OutreachMessage
from apps.signals import collectors

pytestmark = pytest.mark.django_db

SAFE_GET = "apps.common.services.scraper.safe_get"
DELAY = "apps.companies.views.run_company_pipeline.delay"
PAYLOAD = "<img src=x onerror=alert(1)>"
HOSTILE_PAGE = (
    "<html><head><title>&lt;img src=x onerror=alert(1)&gt;</title>"
    '<meta name="description" content="We sell payments software.">'
    "</head><body><h1>Pay</h1><p>Payments for everyone.</p></body></html>"
)


def _result(text, url="https://evil-co.com"):
    return FetchResult(url=url, status_code=200, content_type="text/html", text=text)


def _fetch(url, *args, **kwargs):
    if url.rstrip("/") == "https://evil-co.com":
        return _result(HOSTILE_PAGE)
    raise requests.ConnectionError("no other pages in this test")


@pytest.fixture
def processed(auth_client, user):
    """Ingest through the API, then run the worker body synchronously."""
    with patch(DELAY):
        response = auth_client.post(reverse("company-ingest"), {"url": "https://evil-co.com"}, format="json")
    assert response.status_code == 202
    company = Company.objects.get(owner=user)
    with patch(SAFE_GET, side_effect=_fetch):
        run_company_pipeline.run(company.id)
    company.refresh_from_db()
    return company


def test_pipeline_completes_and_stores_hostile_title_as_plain_text(processed):
    assert processed.status == Company.ProcessingStatus.COMPLETED
    assert processed.name == PAYLOAD  # entity-decoded by the parser, kept verbatim: escaping is the render-time fix
    assert processed.last_error == ""


def test_fallback_outreach_is_cleaned_and_bounded(processed):
    messages = list(OutreachMessage.objects.filter(company=processed))
    assert messages
    for message in messages:
        assert len(message.subject) <= 255 and len(message.body) <= 4000
        assert "\n" not in message.subject and "\x00" not in message.subject + message.body
        assert message.persona_type in OutreachMessage.PersonaType.values
        assert message.message_type in OutreachMessage.MessageType.values
    assert any(PAYLOAD in m.subject + m.body for m in messages)  # carried as data, not stripped


def test_api_json_carries_payload_as_data(auth_client, processed):
    response = auth_client.get(reverse("company-detail", args=[processed.id]))
    assert response["Content-Type"].startswith("application/json")
    data = response.json()
    assert data["name"] == PAYLOAD
    assert any(PAYLOAD in (m["subject"] + m["body"]) for m in data["outreach_messages"])


def test_dashboard_html_escapes_company_name(client, user, processed):
    client.force_login(user)
    html = client.get(reverse("home")).content.decode()
    assert "&lt;img src=x onerror=alert(1)&gt;" in html
    assert PAYLOAD not in html
    assert "<img src=x" not in html


def test_dashboard_html_escapes_hostile_company_url_and_name_in_attributes(client, user, make_company):
    company = make_company(user, url="https://acme.com/?q=%22%3E%3Cscript%3E", name='"><script>alert(1)</script>')
    client.force_login(user)
    html = client.get(reverse("home")).content.decode()
    assert company.name not in html
    assert "<script>alert(1)" not in html


def test_dashboard_has_no_inline_script_body_and_loads_static_js(client, user):
    client.force_login(user)
    html = client.get(reverse("home")).content.decode()
    assert "common/js/dashboard.js" in html
    for attrs, body in re.findall(r"<script\b([^>]*)>(.*?)</script>", html, re.S | re.I):
        assert body.strip() == "" or "application/json" in attrs


# --------------------------------------------------------------------------- SSRF through the pipeline
def test_llm_competitor_pointing_at_metadata_service_is_blanked_and_never_fetched(company):
    llm = [{"name": "Evil", "website": "http://169.254.169.254/latest/meta-data", "reason": "x"}]
    with (
        patch("apps.companies.services.scrape_company_profile", return_value=_profile()),
        patch("apps.companies.services.detect_competitors", return_value=llm),
        patch("apps.companies.services.collect_signals_for_company"),
        patch(SAFE_GET) as safe_get,
    ):
        from apps.companies.services import run_company_intelligence_pipeline

        run_company_intelligence_pipeline(company)

    assert list(Competitor.objects.filter(company=company).values_list("website", flat=True)) == [""]
    safe_get.assert_not_called()


def _profile():
    return {"name": "Acme", "description": "d", "industry": "SaaS", "tech_stack": []}


def test_jobs_collector_does_not_follow_careers_link_to_another_host(company):
    home = '<a href="https://evil.com/careers">Careers</a><a href="http://169.254.169.254/jobs">Jobs</a>'
    with patch("apps.common.services.scraper.fetch_html", return_value=home) as fetch:
        assert collectors.JobPostingsCollector().collect(company) == []
    fetch.assert_called_once_with(company.url)  # only the homepage was requested


def test_fetch_layer_receives_only_the_company_host_when_page_links_elsewhere(company):
    home = _result('<a href="https://evil.com/careers">Careers</a><a href="/jobs">Jobs</a>', url=company.url)
    calls = []

    def fake(url, *a, **k):
        calls.append(url)
        if url == company.url:
            return home
        return _result("<p>We are hiring an engineer</p>", url=url)

    with patch(SAFE_GET, side_effect=fake):
        collectors.JobPostingsCollector().collect(company)
    assert calls == [company.url, "https://example.com/jobs"]


# --------------------------------------------------------------------------- failure oracle
def test_last_error_does_not_echo_scraped_or_internal_text_end_to_end(company):
    boom = requests.ConnectionError("HTTPConnectionPool(host='10.0.0.5', port=6379): refused")
    with patch(SAFE_GET, side_effect=boom), pytest.raises(requests.ConnectionError):
        run_company_pipeline.run(company.id)
    company.refresh_from_db()
    assert company.last_error == MSG_FETCH_FAILED
