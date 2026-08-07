from datetime import timedelta

from django.utils import timezone

from apps.companies.models import Company

from .collectors import DEFAULT_COLLECTORS, BaseSignalCollector
from .models import Signal, build_signal_fingerprint

# How far back a signal still counts toward the live readiness score.
SIGNAL_WINDOW_DAYS = 30
# Cap the total boost any single dimension can receive from signals.
MAX_DIMENSION_BOOST = 30
# Each unit of accumulated signal weight adds this many points to a dimension.
BOOST_PER_WEIGHT = 2


def collect_signals_for_company(
    company: Company,
    collectors: list[BaseSignalCollector] | None = None,
) -> int:
    """Run every collector for a company and persist newly-detected signals.

    Returns the number of new signal rows created. Existing signals (same
    fingerprint) are refreshed so their detected_at stays current.
    """
    collectors = collectors or DEFAULT_COLLECTORS
    created = 0
    for collector in collectors:
        for raw in collector._safe_collect(company):
            fingerprint = build_signal_fingerprint(raw["source"], raw["kind"], raw["title"])
            _, was_created = Signal.objects.update_or_create(
                company=company,
                fingerprint=fingerprint,
                defaults={
                    "source": raw["source"],
                    "kind": raw["kind"],
                    "title": raw["title"][:255],
                    "description": raw.get("description", ""),
                    "url": raw.get("url", ""),
                    "weight": raw.get("weight", 3),
                    "payload": raw.get("payload", {}),
                    "detected_at": timezone.now(),
                },
            )
            if was_created:
                created += 1
    return created


def summarize_recent_signals(company: Company) -> dict:
    """Aggregate recent signals into readiness boosts for intent and change.

    Returned dict is stored on ``BuyerReadinessScore.factors['signals']`` and is
    also useful for the UI ("what moved the score").
    """
    cutoff = timezone.now() - timedelta(days=SIGNAL_WINDOW_DAYS)
    recent = list(company.signals.filter(detected_at__gte=cutoff))

    intent_weight = sum(s.weight for s in recent if s.kind in Signal.INTENT_KINDS)
    change_weight = sum(s.weight for s in recent if s.kind in Signal.CHANGE_KINDS)

    intent_boost = min(intent_weight * BOOST_PER_WEIGHT, MAX_DIMENSION_BOOST)
    change_boost = min(change_weight * BOOST_PER_WEIGHT, MAX_DIMENSION_BOOST)

    counts: dict[str, int] = {}
    for signal in recent:
        counts[signal.kind] = counts.get(signal.kind, 0) + 1

    return {
        "intent_boost": intent_boost,
        "change_boost": change_boost,
        "recent_count": len(recent),
        "window_days": SIGNAL_WINDOW_DAYS,
        "counts_by_kind": counts,
    }
