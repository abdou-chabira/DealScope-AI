"""Pluggable signal collectors.

Each collector inspects a company using free, self-hosted primitives (page
scraping + the existing AI service with its Groq fallback) and returns a list of
raw signal dicts. Adding a new signal source is as simple as writing another
``BaseSignalCollector`` subclass and registering it in ``DEFAULT_COLLECTORS``.

A raw signal dict has the shape::

    {
        "source": Signal.Source,
        "kind": Signal.Kind,
        "title": str,
        "description": str,
        "url": str,
        "weight": int,          # 1-10
        "payload": dict,
    }
"""

from __future__ import annotations

import logging

from apps.common.services import scraper
from apps.common.services.ai import extract_intent_signals
from apps.companies.models import Company

from .models import Signal

logger = logging.getLogger(__name__)

CAREERS_KEYWORDS = ["career", "careers", "jobs", "join-us", "join us", "we're hiring", "hiring", "work-with-us"]
HIRING_ROLE_KEYWORDS = ["sales", "account executive", "revops", "revenue", "marketing", "engineer", "growth"]


class BaseSignalCollector:
    source: str = Signal.Source.WEBSITE

    def collect(self, company: Company) -> list[dict]:
        raise NotImplementedError

    def _safe_collect(self, company: Company) -> list[dict]:
        try:
            return self.collect(company)
        except Exception as exc:  # noqa: BLE001 - one bad source must not break the run
            logger.warning("Signal collector %s failed for %s: %s", type(self).__name__, company.url, exc)
            return []


class JobPostingsCollector(BaseSignalCollector):
    """Detect active hiring by locating and scanning a company's careers page."""

    source = Signal.Source.JOBS

    def collect(self, company: Company) -> list[dict]:
        homepage = scraper.fetch_html(company.url)
        if not homepage:
            return []

        careers_url = scraper.find_internal_link(company.url, homepage, CAREERS_KEYWORDS)
        if not careers_url:
            return []

        careers_html = scraper.fetch_html(careers_url)
        if not careers_html:
            return []

        text = scraper.extract_visible_text(careers_html).lower()
        matched_roles = sorted({role for role in HIRING_ROLE_KEYWORDS if role in text})
        if not matched_roles:
            return []

        # More GTM/eng roles referenced => stronger growth/intent signal (capped).
        weight = min(3 + len(matched_roles), 9)
        return [
            {
                "source": self.source,
                "kind": Signal.Kind.HIRING,
                "title": f"Actively hiring ({len(matched_roles)} role areas)",
                "description": "Careers page references roles in: " + ", ".join(matched_roles),
                "url": careers_url,
                "weight": weight,
                "payload": {"roles": matched_roles},
            }
        ]


class TechChangeCollector(BaseSignalCollector):
    """Detect newly adopted technologies vs. the last known tech stack."""

    source = Signal.Source.TECH

    def collect(self, company: Company) -> list[dict]:
        homepage = scraper.fetch_html(company.url)
        if not homepage:
            return []

        current_stack = set(scraper.detect_tech_stack(homepage))
        known_stack = set(company.tech_stack or [])
        newly_adopted = sorted(current_stack - known_stack)
        if not newly_adopted:
            return []

        return [
            {
                "source": self.source,
                "kind": Signal.Kind.TECH_ADOPTION,
                "title": f"Adopted new technology: {', '.join(newly_adopted)}",
                "description": "New technologies detected on the site since the last profile.",
                "url": company.url,
                "weight": min(2 + len(newly_adopted) * 2, 8),
                "payload": {"new_tech": newly_adopted},
            }
        ]


class NewsFundingCollector(BaseSignalCollector):
    """Use the AI service to extract explicit intent signals from page content."""

    source = Signal.Source.NEWS

    def collect(self, company: Company) -> list[dict]:
        homepage = scraper.fetch_html(company.url)
        if not homepage:
            return []

        page_text = scraper.extract_visible_text(homepage)
        careers_url = scraper.find_internal_link(company.url, homepage, CAREERS_KEYWORDS)
        careers_text = ""
        if careers_url:
            careers_html = scraper.fetch_html(careers_url)
            if careers_html:
                careers_text = scraper.extract_visible_text(careers_html, limit=1500)

        api_key, allow_openai = _resolve_ai_credentials(company)
        raw_signals = extract_intent_signals(
            company.name, page_text, careers_text, api_key=api_key, allow_openai=allow_openai
        )

        valid_kinds = {choice.value for choice in Signal.Kind}
        results: list[dict] = []
        for item in raw_signals:
            title = (item.get("title") or "").strip()
            if not title:
                continue
            kind = (item.get("kind") or Signal.Kind.OTHER).strip().lower()
            if kind not in valid_kinds:
                kind = Signal.Kind.OTHER
            try:
                weight = max(1, min(10, int(item.get("weight", 3))))
            except (TypeError, ValueError):
                weight = 3
            results.append(
                {
                    "source": self.source,
                    "kind": kind,
                    "title": title[:255],
                    "description": (item.get("description") or "").strip(),
                    "url": company.url,
                    "weight": weight,
                    "payload": {},
                }
            )
        return results


def _resolve_ai_credentials(company: Company) -> tuple[str, bool]:
    """Mirror the per-owner OpenAI key / toggle used by the main pipeline."""
    owner = company.owner
    if not owner:
        return "", True
    profile = getattr(owner, "profile", None)
    if not profile:
        return "", True
    allow_openai = profile.openai_integration_enabled
    api_key = (profile.openai_api_key or "") if allow_openai else ""
    return api_key, allow_openai


DEFAULT_COLLECTORS: list[BaseSignalCollector] = [
    JobPostingsCollector(),
    TechChangeCollector(),
    NewsFundingCollector(),
]
