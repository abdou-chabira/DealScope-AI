"""Competitor tracking: snapshotting, change detection and batch resilience."""

from unittest.mock import patch

import pytest

from apps.analysis import services
from apps.analysis.models import Competitor, CompetitorChange

pytestmark = pytest.mark.django_db

SCRAPE = "apps.analysis.services._scrape_competitor"
SUMMARIZE = "apps.analysis.services.summarize_competitor_change"
Type = CompetitorChange.ChangeType


def site(headline="Fast CRM", meta="CRM for startups", pricing="$10/mo", tech=("react",)):
    return {"headline": headline, "meta_description": meta, "pricing_summary": pricing, "tech_stack": list(tech)}


def change_types(competitor):
    return set(competitor.changes.values_list("change_type", flat=True))


def test_replace_company_competitors_replaces_and_defaults(company, competitor):
    services.replace_company_competitors(company, [{"name": "New Co", "website": "https://new.co"}, {"name": None}])

    assert sorted(company.competitors.values_list("name", flat=True)) == ["New Co", "Unknown Competitor"]


@pytest.mark.parametrize(
    "website",
    ["http://10.0.0.1", "javascript:x", "https://x:8080", "http://localhost", "http://169.254.169.254/", 5, None],
)
def test_replace_company_competitors_drops_unsafe_websites(company, website):
    services.replace_company_competitors(company, [{"name": "Evil", "website": website}])
    assert company.competitors.get().website == ""


def test_track_skips_competitor_without_website(company):
    no_site = Competitor.objects.create(company=company, name="Ghost")
    assert services.track_competitor(no_site) == {"tracked": False, "reason": "no_website", "changes": 0}


def test_track_reports_unreachable_site(competitor):
    with patch(SCRAPE, return_value=None):
        assert services.track_competitor(competitor)["reason"] == "unreachable"
    assert not competitor.snapshots.exists()


def test_first_track_records_baseline_snapshot_and_first_seen(competitor):
    with patch(SCRAPE, return_value=site()):
        result = services.track_competitor(competitor)

    assert result == {"tracked": True, "reason": "first_snapshot", "changes": 0}
    assert competitor.snapshots.count() == 1
    assert change_types(competitor) == {Type.FIRST_SEEN}


def test_unchanged_content_creates_no_new_snapshot(competitor):
    with patch(SCRAPE, return_value=site()):
        services.track_competitor(competitor)
        result = services.track_competitor(competitor)

    assert result["reason"] == "unchanged"
    assert competitor.snapshots.count() == 1


def test_detects_every_change_type(competitor):
    with patch(SCRAPE, return_value=site()):
        services.track_competitor(competitor)

    changed = site(headline="AI CRM", meta="CRM with AI agents", pricing="$25/mo", tech=("react", "hubspot"))
    with patch(SCRAPE, return_value=changed), patch(SUMMARIZE, return_value="Now pitches AI agents.") as summarize:
        result = services.track_competitor(competitor, api_key="sk", allow_openai=False)

    assert result == {"tracked": True, "reason": "changed", "changes": 4}
    assert change_types(competitor) == {Type.FIRST_SEEN, Type.HEADLINE, Type.MESSAGING, Type.PRICING, Type.TECH}
    assert competitor.changes.get(change_type=Type.MESSAGING).summary == "Now pitches AI agents."
    assert competitor.changes.get(change_type=Type.TECH).summary == "Adopted new technology: hubspot."
    assert summarize.call_args.kwargs == {"api_key": "sk", "allow_openai": False}
    assert competitor.snapshots.count() == 2


def test_removed_fields_and_dropped_tech_are_not_reported_as_changes(competitor):
    with patch(SCRAPE, return_value=site(tech=("react", "segment"))):
        services.track_competitor(competitor)

    with (
        patch(SCRAPE, return_value=site(headline="", meta="", pricing="", tech=("react",))),
        patch(SUMMARIZE) as summarize,
    ):
        result = services.track_competitor(competitor)

    assert result["changes"] == 0
    summarize.assert_not_called()
    assert competitor.snapshots.count() == 2  # hash differs, so a new snapshot is still stored


def test_content_hash_is_order_insensitive_for_tech():
    assert services._content_hash("h", "m", "p", ["a", "b"]) == services._content_hash("h", "m", "p", ["b", "a"])
    assert services._content_hash("h", "m", "p", ["a"]) != services._content_hash("h2", "m", "p", ["a"])


def test_track_company_competitors_is_resilient(company, competitor):
    Competitor.objects.create(company=company, name="Broken", website="https://broken.com")
    Competitor.objects.create(company=company, name="NoSite")

    def scrape(url):
        if "broken" in url:
            raise RuntimeError("TLS error")
        return site()

    with patch(SCRAPE, side_effect=scrape):
        result = services.track_company_competitors(company)

    assert result == {"company_id": company.id, "competitors_tracked": 1, "changes_detected": 0}


def test_scrape_competitor_reads_homepage_and_pricing_page():
    home = "<html><title>T</title><h1>Ship faster</h1><meta name='description' content='Dev tools'><a href='/pricing'>Pricing</a></html>"
    pricing = "<html><body>Starter $9 Pro $29</body></html>"
    pages = {"https://rival.com": home, "https://rival.com/pricing": pricing}

    with patch("apps.common.services.scraper.fetch_html", side_effect=lambda u, *a, **k: pages.get(u)):
        result = services._scrape_competitor("https://rival.com")

    assert result == {
        "headline": "Ship faster",
        "meta_description": "Dev tools",
        "pricing_summary": "Starter $9 Pro $29",
        "tech_stack": [],
    }


def test_detects_headline_and_tech_changes_from_real_html(competitor, monkeypatch):
    """End to end through the real HTML parsers; only fetch_html is faked."""
    from apps.common.services import scraper

    def serve(html):
        monkeypatch.setattr(scraper, "fetch_html", lambda url, **k: html)

    serve("<h1>Old headline</h1>")
    services.track_competitor(competitor)
    serve('<h1>New headline</h1><script src="hs-scripts.com"></script>')

    assert services.track_competitor(competitor)["changes"] == 2
    change = competitor.changes.get(change_type=Type.HEADLINE)
    assert (change.old_value, change.new_value) == ("Old headline", "New headline")
    assert competitor.changes.get(change_type=Type.TECH).new_value == "hubspot"


def test_llm_competitor_name_and_reason_are_cleaned_and_capped(company):
    services.replace_company_competitors(
        company, [{"name": "Evil\x00\n" + "n" * 400, "website": "", "reason": "r" * 3000}]
    )
    saved = Competitor.objects.get(company=company)
    assert len(saved.name) == 255
    assert "\x00" not in saved.name
    assert "\n" not in saved.name
    assert len(saved.reason) == 1000
