"""Company pipeline Celery task: status transitions."""

from unittest.mock import patch

import pytest
import requests

from apps.common.services.safe_fetch import FetchError, ResponseTooLargeError, UnsafeURLError, UnsupportedContentError
from apps.companies.models import (
    MSG_FETCH_FAILED,
    MSG_PIPELINE_FAILED,
    MSG_UNSUPPORTED_PAGE,
    Company,
)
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
    assert company.last_error == MSG_PIPELINE_FAILED
    assert "scrape blew up" not in company.last_error


@pytest.mark.parametrize(
    "error,message",
    [
        (UnsafeURLError("blocked 10.0.0.5 internal"), MSG_FETCH_FAILED),
        (FetchError("Too many redirects"), MSG_FETCH_FAILED),
        (requests.ConnectionError("conn refused 10.0.0.5:6379"), MSG_FETCH_FAILED),
        (requests.Timeout("timed out 10.0.0.5"), MSG_FETCH_FAILED),
        (requests.HTTPError("500 10.0.0.5"), MSG_FETCH_FAILED),
        (ResponseTooLargeError("big 10.0.0.5"), MSG_UNSUPPORTED_PAGE),
        (UnsupportedContentError("pdf 10.0.0.5"), MSG_UNSUPPORTED_PAGE),
        (KeyError("secret 10.0.0.5"), MSG_PIPELINE_FAILED),
    ],
)
def test_last_error_is_always_a_fixed_message(company, error, message):
    # Call the underlying function: eager retry machinery is not what is under test.
    with patch(PIPELINE, side_effect=error), pytest.raises(type(error)):
        run_company_pipeline.run(company.id)

    company.refresh_from_db()
    assert company.status == Company.ProcessingStatus.FAILED
    assert company.last_error == message
    assert "10.0.0.5" not in company.last_error


def test_unsafe_url_errors_are_not_retried():
    assert not issubclass(UnsafeURLError, run_company_pipeline.autoretry_for)


def test_task_retries_only_network_errors():
    assert run_company_pipeline.autoretry_for == (requests.RequestException,)


def test_soft_time_limit_is_stored_as_a_fixed_message(company):
    from celery.exceptions import SoftTimeLimitExceeded

    with patch(PIPELINE, side_effect=SoftTimeLimitExceeded()), pytest.raises(SoftTimeLimitExceeded):
        run_company_pipeline.run(company.id)

    company.refresh_from_db()
    assert company.status == Company.ProcessingStatus.FAILED
    assert company.last_error == MSG_FETCH_FAILED


def test_fetch_timeout_is_not_retried():
    from apps.common.services.safe_fetch import FetchTimeoutError

    assert not issubclass(FetchTimeoutError, run_company_pipeline.autoretry_for)


def test_unresolvable_and_blocked_hosts_are_indistinguishable(company):
    """Same attempts, same status, same last_error: no oracle for which internal names exist."""
    from apps.common.services.safe_fetch import safe_get

    def outcome(answers):
        Company.objects.filter(pk=company.pk).update(status=Company.ProcessingStatus.PENDING, last_error="")
        calls = []

        def resolver(host, port):
            calls.append(host)
            if isinstance(answers, Exception):
                raise answers
            return answers

        def pipeline(c):
            safe_get("https://db.prod.corp-example.com/", resolver=resolver)

        with (
            patch(PIPELINE, side_effect=pipeline),
            patch.object(run_company_pipeline, "retry") as retry,
            pytest.raises(FetchError) as info,
        ):
            run_company_pipeline.run(company.id)
        company.refresh_from_db()
        return type(info.value).__mro__[1], company.status, company.last_error, len(calls), retry.called

    blocked = outcome(["10.0.0.5"])
    unresolved = outcome(OSError("nxdomain"))
    assert blocked[1:] == unresolved[1:]
    assert blocked[1:] == (Company.ProcessingStatus.FAILED, MSG_FETCH_FAILED, 1, False)


def test_soft_limit_inside_a_collector_fails_the_row_instead_of_leaving_it_processing(company):
    """fetch_html used to swallow SoftTimeLimitExceeded, so the hard kill left status=processing."""
    from celery.exceptions import SoftTimeLimitExceeded

    profile = {"name": "Acme", "description": "d", "industry": "saas", "tech_stack": []}
    svc = "apps.companies.services"
    with (
        patch(f"{svc}.scrape_company_profile", return_value=profile),
        patch(f"{svc}.generate_company_summary", return_value={}),
        patch(f"{svc}.generate_sales_insights", return_value={}),
        patch(f"{svc}.detect_competitors", return_value=[]),
        patch("apps.common.services.scraper.safe_get", side_effect=SoftTimeLimitExceeded()),
        pytest.raises(SoftTimeLimitExceeded),
    ):
        run_company_pipeline.run(company.id)

    company.refresh_from_db()
    assert company.status == Company.ProcessingStatus.FAILED
    assert company.last_error == MSG_FETCH_FAILED
