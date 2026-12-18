from apps.common.services import scraper
from apps.signals.collectors import BaseSignalCollector, JobPostingsCollector
from apps.signals.models import Signal
from apps.signals.services import collect_signals_for_company

RAW = {"source": "news", "kind": "funding", "title": "Raised a seed round", "weight": 7}


class Works(BaseSignalCollector):
    def collect(self, company):
        return [RAW]


class Breaks(BaseSignalCollector):
    def collect(self, company):
        raise RuntimeError("site down")


def test_same_signal_is_stored_only_once(company):
    assert collect_signals_for_company(company, [Works()]) == 1
    assert collect_signals_for_company(company, [Works()]) == 0
    assert Signal.objects.count() == 1


def test_one_broken_collector_does_not_stop_the_others(company):
    assert collect_signals_for_company(company, [Breaks(), Works()]) == 1


def test_job_collector_reads_the_careers_page(company, monkeypatch):
    pages = {
        "https://acme.test": '<a href="/careers">Careers</a>',
        "https://acme.test/careers": "<p>Account Executive, Growth lead</p>",
    }
    monkeypatch.setattr(scraper, "fetch_html", lambda url, **k: pages.get(url))
    [signal] = JobPostingsCollector().collect(company)
    assert signal["kind"] == "hiring"
    assert signal["payload"]["roles"] == ["account executive", "growth"]
