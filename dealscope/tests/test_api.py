from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

from apps.companies.models import Company


@pytest.fixture
def enqueue(monkeypatch):
    delay = mock.Mock()
    monkeypatch.setattr("apps.companies.views.run_company_pipeline.delay", delay)
    return delay


def test_login_is_required(db):
    assert APIClient().get(reverse("company-list")).status_code in (401, 403)


def test_ingest_creates_the_company_and_queues_the_pipeline(api, user, enqueue):
    response = api.post(reverse("company-ingest"), {"url": "https://new.test/"})
    assert response.status_code == 202
    company = Company.objects.get(owner=user)
    assert company.url == "https://new.test"
    enqueue.assert_called_once_with(company.id)


def test_ingest_rejects_an_invalid_url(api, enqueue):
    assert api.post(reverse("company-ingest"), {"url": "nope"}).status_code == 400
    enqueue.assert_not_called()


def test_users_only_see_their_own_companies(api, company):
    other = get_user_model().objects.create_user("other", password="pw")
    foreign = Company.objects.create(owner=other, name="Foreign", url="https://foreign.test")
    assert [c["name"] for c in api.get(reverse("company-list")).json()] == ["Acme"]
    assert api.get(reverse("company-detail", args=[foreign.pk])).status_code == 404
    assert api.post(reverse("company-reprocess", args=[foreign.pk])).status_code == 404
