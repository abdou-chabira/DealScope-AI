import hashlib
import logging
from collections.abc import Iterable

from celery.exceptions import SoftTimeLimitExceeded

from apps.common.services import scraper
from apps.common.services.ai import summarize_competitor_change
from apps.common.services.credentials import resolve_ai_credentials
from apps.common.services.safe_fetch import UnsafeURLError, check_url_syntax
from apps.common.text import clean_text
from apps.companies.models import Company

from .models import Competitor, CompetitorChange, CompetitorSnapshot

logger = logging.getLogger(__name__)

PRICING_KEYWORDS = ["pricing", "plans", "price", "buy"]
PRICING_TEXT_LIMIT = 1500


def _safe_website(value: object) -> str:
    """LLM-provided websites are untrusted: keep one only if it passes the outbound-URL syntax check."""
    if not isinstance(value, str) or len(value) > 200:
        return ""
    try:
        check_url_syntax(value.strip())
    except UnsafeURLError:
        return ""
    return value.strip()


def replace_company_competitors(company: Company, competitors: Iterable[dict[str, str]]) -> None:
    Competitor.objects.filter(company=company).delete()
    for competitor in competitors:
        Competitor.objects.create(
            company=company,
            name=clean_text(competitor.get("name"), 255, single_line=True) or "Unknown Competitor",
            website=_safe_website(competitor.get("website")),
            reason=clean_text(competitor.get("reason"), 1000),
        )


def _content_hash(headline: str, meta_description: str, pricing_summary: str, tech_stack: list[str]) -> str:
    raw = "|".join([headline, meta_description, pricing_summary, ",".join(sorted(tech_stack))])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _scrape_competitor(website: str) -> dict | None:
    """Capture the fields we track for a competitor, or None if unreachable."""
    homepage = scraper.fetch_html(website)
    if not homepage:
        return None

    headline = scraper.extract_headline(homepage)
    meta_description = scraper.extract_meta_description(homepage)
    tech_stack = scraper.detect_tech_stack(homepage)

    pricing_summary = ""
    pricing_url = scraper.find_internal_link(website, homepage, PRICING_KEYWORDS)
    if pricing_url:
        pricing_html = scraper.fetch_html(pricing_url)
        if pricing_html:
            pricing_summary = scraper.extract_visible_text(pricing_html, limit=PRICING_TEXT_LIMIT)

    return {
        "headline": headline,
        "meta_description": meta_description,
        "pricing_summary": pricing_summary,
        "tech_stack": tech_stack,
    }


def _diff_snapshots(
    competitor: Competitor,
    previous: CompetitorSnapshot,
    scraped: dict,
    api_key: str,
    allow_openai: bool,
) -> list[CompetitorChange]:
    changes: list[CompetitorChange] = []

    if scraped["headline"] and scraped["headline"] != previous.headline:
        changes.append(
            CompetitorChange(
                competitor=competitor,
                change_type=CompetitorChange.ChangeType.HEADLINE,
                summary=f'Headline changed to "{scraped["headline"]}".',
                old_value=previous.headline,
                new_value=scraped["headline"],
            )
        )

    if scraped["meta_description"] and scraped["meta_description"] != previous.meta_description:
        ai_summary = summarize_competitor_change(
            competitor.name,
            previous.meta_description,
            scraped["meta_description"],
            api_key=api_key,
            allow_openai=allow_openai,
        )
        changes.append(
            CompetitorChange(
                competitor=competitor,
                change_type=CompetitorChange.ChangeType.MESSAGING,
                summary=ai_summary,
                old_value=previous.meta_description,
                new_value=scraped["meta_description"],
            )
        )

    if scraped["pricing_summary"] and scraped["pricing_summary"] != previous.pricing_summary:
        changes.append(
            CompetitorChange(
                competitor=competitor,
                change_type=CompetitorChange.ChangeType.PRICING,
                summary="Pricing page content changed.",
                old_value=previous.pricing_summary[:500],
                new_value=scraped["pricing_summary"][:500],
            )
        )

    new_tech = sorted(set(scraped["tech_stack"]) - set(previous.tech_stack or []))
    if new_tech:
        changes.append(
            CompetitorChange(
                competitor=competitor,
                change_type=CompetitorChange.ChangeType.TECH,
                summary=f"Adopted new technology: {', '.join(new_tech)}.",
                old_value=", ".join(previous.tech_stack or []),
                new_value=", ".join(scraped["tech_stack"]),
            )
        )

    return changes


def track_competitor(competitor: Competitor, api_key: str = "", allow_openai: bool = True) -> dict:
    """Capture a fresh snapshot of one competitor and record any changes.

    Returns a small result dict. No-ops (unchanged content, no website, or an
    unreachable site) are reported rather than raised.
    """
    if not competitor.website:
        return {"tracked": False, "reason": "no_website", "changes": 0}

    scraped = _scrape_competitor(competitor.website)
    if scraped is None:
        return {"tracked": False, "reason": "unreachable", "changes": 0}

    content_hash = _content_hash(
        scraped["headline"], scraped["meta_description"], scraped["pricing_summary"], scraped["tech_stack"]
    )
    previous = competitor.snapshots.first()  # ordering = -captured_at

    if previous is None:
        CompetitorSnapshot.objects.create(competitor=competitor, content_hash=content_hash, **scraped)
        CompetitorChange.objects.create(
            competitor=competitor,
            change_type=CompetitorChange.ChangeType.FIRST_SEEN,
            summary=f"Started tracking {competitor.name}.",
            new_value=scraped["headline"],
        )
        return {"tracked": True, "reason": "first_snapshot", "changes": 0}

    if previous.content_hash == content_hash:
        return {"tracked": True, "reason": "unchanged", "changes": 0}

    changes = _diff_snapshots(competitor, previous, scraped, api_key, allow_openai)
    CompetitorSnapshot.objects.create(competitor=competitor, content_hash=content_hash, **scraped)
    if changes:
        CompetitorChange.objects.bulk_create(changes)
    return {"tracked": True, "reason": "changed", "changes": len(changes)}


def track_company_competitors(company: Company) -> dict:
    """Track every competitor of a company. Resilient to per-competitor failures."""
    api_key, allow_openai = resolve_ai_credentials(company.owner)
    tracked = 0
    changes = 0
    for competitor in company.competitors.all():
        try:
            result = track_competitor(competitor, api_key=api_key, allow_openai=allow_openai)
        except SoftTimeLimitExceeded:
            raise
        except Exception as exc:  # noqa: BLE001 - one competitor must not break the batch
            logger.warning("Competitor tracking failed for %s: %s", competitor.website, exc)
            continue
        if result["tracked"]:
            tracked += 1
        changes += result["changes"]
    return {"company_id": company.id, "competitors_tracked": tracked, "changes_detected": changes}
