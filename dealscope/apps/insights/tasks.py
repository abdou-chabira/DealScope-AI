from celery import shared_task

from apps.companies.models import Company

from .services import upsert_buyer_readiness_score


@shared_task
def recalculate_buyer_readiness_scores_daily() -> dict[str, int]:
    processed = 0
    for company in Company.objects.select_related("insight").iterator():
        upsert_buyer_readiness_score(company)
        processed += 1

    return {"processed": processed}
