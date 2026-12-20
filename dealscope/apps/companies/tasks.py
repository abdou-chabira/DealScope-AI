import logging

import requests
from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded

from apps.common.services.safe_fetch import FetchError, ResponseTooLargeError, UnsupportedContentError

from .models import MSG_FETCH_FAILED, MSG_PIPELINE_FAILED, MSG_UNSUPPORTED_PAGE, Company
from .services import run_company_intelligence_pipeline

logger = logging.getLogger(__name__)


def _public_error_message(exc: Exception) -> str:
    """Map an exception to one of three fixed messages; exception text never reaches the DB."""
    if isinstance(exc, (ResponseTooLargeError, UnsupportedContentError)):
        return MSG_UNSUPPORTED_PAGE
    if isinstance(exc, (FetchError, requests.RequestException, SoftTimeLimitExceeded)):
        return MSG_FETCH_FAILED
    return MSG_PIPELINE_FAILED


# Only transient network failures (scraping the target site) are worth retrying.
# Programming errors and bad data fail fast so they surface instead of looping.
@shared_task(
    bind=True,
    autoretry_for=(requests.RequestException,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 2},
)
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
        logger.warning("Pipeline failed for company %s (%s)", company.id, type(exc).__name__, exc_info=True)
        company.last_error = _public_error_message(exc)
        company.save(update_fields=["status", "last_error", "updated_at"])
        raise
