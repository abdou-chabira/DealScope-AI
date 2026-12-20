import importlib

import pytest

from apps.companies.models import MSG_PIPELINE_FAILED, Company

pytestmark = pytest.mark.django_db


def test_scrub_rewrites_non_empty_last_error_only(company, make_company):
    migration = importlib.import_module("apps.companies.migrations.0004_scrub_last_error")
    company.last_error = "HTTPConnectionPool(host='10.0.0.5', port=6379): refused"
    company.save()
    clean = make_company(company.owner, url="https://other.com")

    class _Apps:
        @staticmethod
        def get_model(app, model):
            return Company

    migration.scrub_last_error(_Apps, None)

    company.refresh_from_db()
    clean.refresh_from_db()
    assert company.last_error == MSG_PIPELINE_FAILED
    assert clean.last_error == ""
    assert migration.MSG_PIPELINE_FAILED == MSG_PIPELINE_FAILED
