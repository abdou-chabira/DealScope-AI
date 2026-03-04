from celery import shared_task

from .models import Company
from .services import run_company_intelligence_pipeline


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_kwargs={"max_retries": 2})
def run_company_pipeline(self, company_id: int) -> None:
    company = Company.objects.select_related("owner", "owner__profile").get(id=company_id)
    company.status = Company.ProcessingStatus.PROCESSING
    company.last_error = ""
    company.save(update_fields=["status", "last_error", "updated_at"])

    try:
        run_company_intelligence_pipeline(company)

        company.status = Company.ProcessingStatus.COMPLETED
        company.save(update_fields=["status", "updated_at"])

    except Exception as exc:
        company.status = Company.ProcessingStatus.FAILED
        company.last_error = str(exc)
        company.save(update_fields=["status", "last_error", "updated_at"])
        raise
