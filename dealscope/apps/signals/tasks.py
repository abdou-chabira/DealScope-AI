import logging

from celery import shared_task

from apps.companies.models import Company
from apps.insights.services import upsert_buyer_readiness_score

from .services import collect_signals_for_company

logger = logging.getLogger(__name__)


@shared_task
def collect_signals_for_company_task(company_id: int) -> dict[str, int]:
    company = Company.objects.select_related("owner", "owner__profile").filter(id=company_id).first()
    if company is None:  # deleted between fan-out and execution
        return {"company_id": company_id, "created": 0}
    created = collect_signals_for_company(company)
    # Re-score immediately so fresh signals move the readiness score.
    upsert_buyer_readiness_score(company)
    return {"company_id": company_id, "created": created}


@shared_task
def collect_signals_for_all_companies() -> dict[str, int]:
    """Fan out one task per company so each gets its own Celery time budget."""
    ids = list(Company.objects.values_list("id", flat=True))
    for company_id in ids:
        collect_signals_for_company_task.delay(company_id)
    return {"queued": len(ids)}
