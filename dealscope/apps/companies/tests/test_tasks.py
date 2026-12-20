"""Company pipeline Celery task: status transitions."""

from unittest.mock import patch

import pytest

from apps.companies.models import Company
from apps.companies.tasks import run_company_pipeline

pytestmark = pytest.mark.django_db

PIPELINE = "apps.companies.tasks.run_company_intelligence_pipeline"


def test_task_marks_company_completed_on_success(company):
    company.status = Company.ProcessingStatus.PENDING
    company.save()

    with patch(PIPELINE) as pipeline:
        run_company_pipeline(company.id)

    company.refresh_from_db()
    assert company.status == Company.ProcessingStatus.COMPLETED
    pipeline.assert_called_once()


def test_task_marks_company_failed_and_records_error(company):
    with patch(PIPELINE, side_effect=ValueError("scrape blew up")):
        with pytest.raises(ValueError):
            run_company_pipeline(company.id)

    company.refresh_from_db()
    assert company.status == Company.ProcessingStatus.FAILED
    assert company.last_error == "scrape blew up"


def test_task_retries_only_network_errors():
    import requests

    assert run_company_pipeline.autoretry_for == (requests.RequestException,)
