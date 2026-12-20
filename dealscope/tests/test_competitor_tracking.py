import pytest

from apps.analysis.models import Competitor
from apps.analysis.services import track_competitor
from apps.common.services import scraper


@pytest.fixture
def competitor(company):
    return Competitor.objects.create(company=company, name="Rival", website="https://rival.test")


def serve(monkeypatch, html):
    monkeypatch.setattr(scraper, "fetch_html", lambda url, **k: html)


def test_first_visit_records_a_baseline(competitor, monkeypatch):
    serve(monkeypatch, "<h1>Old headline</h1>")
    assert track_competitor(competitor)["reason"] == "first_snapshot"
    assert competitor.changes.get().change_type == "first_seen"


def test_unchanged_site_adds_nothing(competitor, monkeypatch):
    serve(monkeypatch, "<h1>Same</h1>")
    track_competitor(competitor)
    assert track_competitor(competitor)["reason"] == "unchanged"
    assert competitor.snapshots.count() == 1


def test_new_headline_and_tech_are_detected(competitor, monkeypatch):
    serve(monkeypatch, "<h1>Old headline</h1>")
    track_competitor(competitor)
    serve(monkeypatch, '<h1>New headline</h1><script src="hs-scripts.com"></script>')
    assert track_competitor(competitor)["changes"] == 2
    change = competitor.changes.get(change_type="headline")
    assert (change.old_value, change.new_value) == ("Old headline", "New headline")
    assert competitor.changes.get(change_type="tech").new_value == "hubspot"


def test_unreachable_site_is_reported(competitor, monkeypatch):
    serve(monkeypatch, None)
    assert track_competitor(competitor) == {"tracked": False, "reason": "unreachable", "changes": 0}
