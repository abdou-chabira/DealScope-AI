"""Baseline API tests: auth, tenant isolation and the async ingest contract."""
from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.companies.models import Company

pytestmark = pytest.mark.django_db


def test_list_requires_authentication(api_client):
    response = api_client.get(reverse("company-list"))
    assert response.status_code in (401, 403)


def test_list_only_returns_own_companies(auth_client, company, other_user):
    Company.objects.create(owner=other_user, name="secret.io", url="https://secret.io")

    response = auth_client.get(reverse("company-list"))

    assert response.status_code == 200
    rows = response.json()
    assert [row["id"] for row in rows] == [company.id]


def test_detail_returns_404_for_other_users_company(auth_client, other_user):
    foreign = Company.objects.create(owner=other_user, name="secret.io", url="https://secret.io")

    response = auth_client.get(reverse("company-detail", args=[foreign.id]))

    assert response.status_code == 404


def test_reprocess_returns_404_for_other_users_company(auth_client, other_user):
    foreign = Company.objects.create(owner=other_user, name="secret.io", url="https://secret.io")

    with patch("apps.companies.views.run_company_pipeline.delay") as delay:
        response = auth_client.post(reverse("company-reprocess", args=[foreign.id]))

    assert response.status_code == 404
    delay.assert_not_called()


def test_ingest_creates_company_and_enqueues_pipeline(auth_client, user):
    with patch("apps.companies.views.run_company_pipeline.delay") as delay:
        response = auth_client.post(reverse("company-ingest"), {"url": "https://acme.com/"}, format="json")

    assert response.status_code == 202
    company = Company.objects.get(owner=user)
    assert company.url == "https://acme.com"
    assert response.json() == {"company_id": company.id, "status": "pending", "message": "Processing started."}
    delay.assert_called_once_with(company.id)


def test_ingest_rejects_invalid_url(auth_client):
    with patch("apps.companies.views.run_company_pipeline.delay") as delay:
        response = auth_client.post(reverse("company-ingest"), {"url": "not a url"}, format="json")

    assert response.status_code == 400
    assert "url" in response.json()
    delay.assert_not_called()
