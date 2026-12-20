"""Signal persistence (dedupe) and aggregation into readiness boosts."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.signals import services
from apps.signals.collectors import BaseSignalCollector
from apps.signals.models import Signal, build_signal_fingerprint

pytestmark = pytest.mark.django_db


class StubCollector(BaseSignalCollector):
    def __init__(self, signals=None, error=None):
        self.signals = signals or []
        self.error = error

    def collect(self, company):
        if self.error:
            raise self.error
        return self.signals


def raw(title="Hiring AEs", kind="hiring", source="jobs", **extra):
    return {"source": source, "kind": kind, "title": title, **extra}


def test_fingerprint_is_case_and_whitespace_insensitive_on_title():
    assert build_signal_fingerprint("jobs", "hiring", "  Hiring AEs ") == build_signal_fingerprint(
        "jobs", "hiring", "hiring aes"
    )
    assert build_signal_fingerprint("jobs", "hiring", "x") != build_signal_fingerprint("news", "hiring", "x")


def test_collect_persists_new_signals_and_returns_count(company):
    created = services.collect_signals_for_company(
        company, [StubCollector([raw(), raw("Raised Series B", "funding", "news")])]
    )

    assert created == 2
    assert company.signals.count() == 2


def test_collect_dedupes_by_fingerprint_and_refreshes_detected_at(company):
    services.collect_signals_for_company(company, [StubCollector([raw(weight=3)])])
    old = timezone.now() - timedelta(days=10)
    Signal.objects.update(detected_at=old)

    created = services.collect_signals_for_company(company, [StubCollector([raw("HIRING aes", weight=7)])])

    signal = company.signals.get()
    assert created == 0
    assert signal.weight == 7
    assert signal.detected_at > old


def test_same_signal_for_different_companies_is_not_deduped(company, foreign_company):
    services.collect_signals_for_company(company, [StubCollector([raw()])])
    services.collect_signals_for_company(foreign_company, [StubCollector([raw()])])

    assert Signal.objects.count() == 2


def test_a_failing_collector_does_not_stop_others(company):
    created = services.collect_signals_for_company(
        company, [StubCollector(error=RuntimeError("site down")), StubCollector([raw()])]
    )
    assert created == 1


def test_long_titles_are_truncated(company):
    services.collect_signals_for_company(company, [StubCollector([raw("x" * 400)])])
    assert len(company.signals.get().title) == 255


def test_defaults_applied_for_optional_fields(company):
    services.collect_signals_for_company(company, [StubCollector([raw()])])
    signal = company.signals.get()
    assert (signal.weight, signal.description, signal.url, signal.payload) == (3, "", "", {})


# --------------------------------------------------------------------------- summarize
def make_signal(company, kind, weight, days_ago=0, title=None):
    signal = Signal.objects.create(
        company=company, source="news", kind=kind, title=title or f"{kind}-{weight}-{days_ago}", weight=weight
    )
    if days_ago:
        Signal.objects.filter(pk=signal.pk).update(detected_at=timezone.now() - timedelta(days=days_ago))
    return signal


def test_summary_of_no_signals_is_zero(company):
    summary = services.summarize_recent_signals(company)
    assert summary == {"intent_boost": 0, "change_boost": 0, "recent_count": 0, "window_days": 30, "counts_by_kind": {}}


def test_summary_maps_kinds_to_dimensions(company):
    make_signal(company, "funding", 3)
    make_signal(company, "expansion", 2)
    make_signal(company, "leadership", 1)
    make_signal(company, "other", 1)

    summary = services.summarize_recent_signals(company)

    assert summary["intent_boost"] == (3 + 2) * services.BOOST_PER_WEIGHT
    assert summary["change_boost"] == (1 + 1) * services.BOOST_PER_WEIGHT
    assert summary["counts_by_kind"] == {"funding": 1, "expansion": 1, "leadership": 1, "other": 1}


def test_summary_caps_boost_per_dimension(company):
    for i in range(5):
        make_signal(company, "hiring", 10, title=f"h{i}")

    assert services.summarize_recent_signals(company)["intent_boost"] == services.MAX_DIMENSION_BOOST


def test_summary_ignores_signals_outside_window(company):
    make_signal(company, "hiring", 5, days_ago=services.SIGNAL_WINDOW_DAYS + 1)
    make_signal(company, "hiring", 2, days_ago=services.SIGNAL_WINDOW_DAYS - 1)

    summary = services.summarize_recent_signals(company)

    assert summary["recent_count"] == 1
    assert summary["intent_boost"] == 4
