import logging

from celery import shared_task

from apps.companies.models import Company

from .services import track_company_competitors

logger = logging.getLogger(__name__)


@shared_task
def track_competitor_changes_for_company(company_id: int) -> dict:
    company = Company.objects.select_related("owner", "owner__profile").get(id=company_id)
    return track_company_competitors(company)


@shared_task
def track_all_competitor_changes() -> dict[str, int]:
    processed = 0
    changes_total = 0
    for company in Company.objects.select_related("owner", "owner__profile").iterator():
        try:
            result = track_company_competitors(company)
            changes_total += result["changes_detected"]
            processed += 1
        except Exception as exc:  # noqa: BLE001 - keep the nightly run going
            logger.warning("Competitor tracking failed for company %s: %s", company.id, exc)
    return {"processed": processed, "changes_detected": changes_total}
