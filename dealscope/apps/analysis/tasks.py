import logging

from celery import shared_task

from apps.companies.models import Company

from .services import track_company_competitors

logger = logging.getLogger(__name__)


@shared_task
def track_competitor_changes_for_company(company_id: int) -> dict:
    company = Company.objects.select_related("owner", "owner__profile").filter(id=company_id).first()
    if company is None:  # deleted between fan-out and execution
        return {"company_id": company_id, "competitors_tracked": 0, "changes_detected": 0}
    return track_company_competitors(company)


@shared_task
def track_all_competitor_changes() -> dict[str, int]:
    """Fan out one task per company so each gets its own Celery time budget."""
    ids = list(Company.objects.values_list("id", flat=True))
    for company_id in ids:
        track_competitor_changes_for_company.delay(company_id)
    return {"queued": len(ids)}
