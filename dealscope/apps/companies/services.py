from django.contrib.auth import get_user_model
from urllib.parse import urlparse

from django.db import transaction

import logging

from apps.analysis.services import replace_company_competitors, track_company_competitors
from apps.common.services.ai import (
    detect_competitors,
    generate_company_summary,
    generate_outreach_messages,
    generate_sales_insights,
)
from apps.common.services.scraper import scrape_company_profile
from apps.insights.services import upsert_buyer_readiness_score, upsert_company_insight
from apps.outreach.services import replace_outreach_messages
from apps.signals.services import collect_signals_for_company

from .models import Company

logger = logging.getLogger(__name__)

User = get_user_model()


def normalize_company_url(url: str) -> str:
    return url.strip().rstrip("/")


def infer_company_name(url: str) -> str:
    parsed = urlparse(url)
    return parsed.netloc.replace("www.", "")


def get_or_create_company_from_url(url: str, owner: User) -> tuple[Company, bool]:
    normalized_url = normalize_company_url(url)
    default_name = infer_company_name(normalized_url)
    return Company.objects.get_or_create(
        owner=owner,
        url=normalized_url,
        defaults={"name": default_name, "status": Company.ProcessingStatus.PENDING},
    )


def _resolve_openai_api_key_for_company(company: Company) -> str:
    if not company.owner:
        return ""
    profile = getattr(company.owner, "profile", None)
    if not profile or not profile.openai_integration_enabled:
        return ""
    return (profile.openai_api_key if profile else "") or ""


def _is_openai_enabled_for_company(company: Company) -> bool:
    if not company.owner:
        return True
    profile = getattr(company.owner, "profile", None)
    if not profile:
        return True
    return profile.openai_integration_enabled


def run_company_intelligence_pipeline(company: Company) -> Company:
    user_openai_api_key = _resolve_openai_api_key_for_company(company)
    openai_enabled = _is_openai_enabled_for_company(company)
    profile = scrape_company_profile(company.url)

    company.name = profile["name"] or company.name
    company.description = profile["description"]
    company.industry = profile["industry"]
    company.tech_stack = profile["tech_stack"]
    company.save(update_fields=["name", "description", "industry", "tech_stack", "updated_at"])

    summary_data = generate_company_summary(
        company.name,
        company.description,
        company.industry,
        user_openai_api_key,
        allow_openai=openai_enabled,
    )
    sales_data = generate_sales_insights(
        company.name,
        company.description,
        company.industry,
        user_openai_api_key,
        allow_openai=openai_enabled,
    )
    competitor_data = detect_competitors(
        company.name,
        company.description,
        user_openai_api_key,
        allow_openai=openai_enabled,
    )

    # Collect fresh buyer-intent signals before scoring so they feed readiness.
    # Network-bound and best-effort: a failure here must not fail the pipeline.
    try:
        collect_signals_for_company(company)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Signal collection failed for company %s: %s", company.id, exc)

    with transaction.atomic():
        insight = upsert_company_insight(company, summary_data, sales_data)
        replace_company_competitors(company, competitor_data)

        outreach_messages = generate_outreach_messages(
            company.name,
            insight.summary,
            insight.pain_points,
            user_openai_api_key,
            allow_openai=openai_enabled,
        )
        replace_outreach_messages(company, outreach_messages)
        upsert_buyer_readiness_score(company, insight)

    # Capture a first competitor snapshot baseline (best-effort, network-bound).
    try:
        track_company_competitors(company)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Competitor tracking failed for company %s: %s", company.id, exc)

    return company
