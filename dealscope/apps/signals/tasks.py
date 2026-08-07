import logging

from celery import shared_task

from apps.companies.models import Company
from apps.insights.services import upsert_buyer_readiness_score

from .services import collect_signals_for_company

logger = logging.getLogger(__name__)


@shared_task
def collect_signals_for_company_task(company_id: int) -> dict[str, int]:
    company = Company.objects.select_related("owner", "owner__profile").get(id=company_id)
    created = collect_signals_for_company(company)
    # Re-score immediately so fresh signals move the readiness score.
    upsert_buyer_readiness_score(company)
    return {"company_id": company_id, "created": created}


@shared_task
def collect_signals_for_all_companies() -> dict[str, int]:
    processed = 0
    created_total = 0
    for company in Company.objects.select_related("owner", "owner__profile").iterator():
        try:
            created_total += collect_signals_for_company(company)
            upsert_buyer_readiness_score(company)
            processed += 1
        except Exception as exc:  # noqa: BLE001 - keep the nightly run going
            logger.warning("Signal collection failed for company %s: %s", company.id, exc)
    return {"processed": processed, "created": created_total}
