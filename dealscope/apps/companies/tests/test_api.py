"""Companies API: auth, tenant isolation, ingest/reprocess contract and list filters."""

from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.companies.models import Company
from apps.insights.models import BuyerReadinessScore

pytestmark = pytest.mark.django_db

DELAY = "apps.companies.views.run_company_pipeline.delay"


# --------------------------------------------------------------------------- auth
@pytest.mark.parametrize(
    "method,name,args",
    [
        ("get", "company-list", []),
        ("post", "company-ingest", []),
        ("get", "company-detail", [1]),
        ("post", "company-reprocess", [1]),
    ],
)
def test_endpoints_require_authentication(api_client, method, name, args):
    response = getattr(api_client, method)(reverse(name, args=args))
    assert response.status_code in (401, 403)


# --------------------------------------------------------------------------- tenant isolation
def test_list_only_returns_own_companies(auth_client, company, foreign_company):
    response = auth_client.get(reverse("company-list"))

    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [company.id]


def test_detail_returns_404_for_other_users_company(auth_client, foreign_company):
    response = auth_client.get(reverse("company-detail", args=[foreign_company.id]))
    assert response.status_code == 404


def test_reprocess_returns_404_for_other_users_company(auth_client, foreign_company):
    with patch(DELAY) as delay:
        response = auth_client.post(reverse("company-reprocess", args=[foreign_company.id]))

    assert response.status_code == 404
    delay.assert_not_called()


def test_ingesting_a_url_another_user_owns_creates_a_separate_company(auth_client, user, foreign_company):
    with patch(DELAY):
        response = auth_client.post(reverse("company-ingest"), {"url": foreign_company.url}, format="json")

    assert response.status_code == 202
    assert response.json()["company_id"] != foreign_company.id
    assert Company.objects.filter(url=foreign_company.url).count() == 2


# --------------------------------------------------------------------------- detail contract
def test_detail_returns_expected_shape(auth_client, company):
    response = auth_client.get(reverse("company-detail", args=[company.id]))

    assert response.status_code == 200
    body = response.json()
    assert set(body) >= {
        "id",
        "name",
        "url",
        "status",
        "tech_stack",
        "insight",
        "readiness_score",
        "competitors",
        "outreach_messages",
    }
    assert body["insight"] is None and body["readiness_score"] is None


# --------------------------------------------------------------------------- ingest
def test_ingest_creates_company_and_enqueues_pipeline(auth_client, user):
    with patch(DELAY) as delay:
        response = auth_client.post(reverse("company-ingest"), {"url": "https://acme.com/"}, format="json")

    assert response.status_code == 202
    company = Company.objects.get(owner=user)
    assert company.url == "https://acme.com"
    assert company.name == "acme.com"
    assert response.json() == {"company_id": company.id, "status": "pending", "message": "Processing started."}
    delay.assert_called_once_with(company.id)


@pytest.mark.parametrize("payload", [{"url": "not a url"}, {"url": ""}, {}, {"url": "ftp//x"}])
def test_ingest_rejects_invalid_payload(auth_client, payload):
    with patch(DELAY) as delay:
        response = auth_client.post(reverse("company-ingest"), payload, format="json")

    assert response.status_code == 400
    assert "url" in response.json()
    delay.assert_not_called()


def test_ingest_of_completed_company_does_not_reenqueue(auth_client, company):
    with patch(DELAY) as delay:
        response = auth_client.post(reverse("company-ingest"), {"url": company.url}, format="json")

    assert response.status_code == 202
    assert response.json()["company_id"] == company.id
    assert response.json()["status"] == "completed"
    delay.assert_not_called()


def test_ingest_of_failed_company_resets_and_reenqueues(auth_client, company):
    company.status = Company.ProcessingStatus.FAILED
    company.last_error = "boom"
    company.save()

    with patch(DELAY) as delay:
        auth_client.post(reverse("company-ingest"), {"url": company.url}, format="json")

    company.refresh_from_db()
    assert company.status == Company.ProcessingStatus.PENDING
    assert company.last_error == ""
    delay.assert_called_once_with(company.id)


def test_ingest_is_idempotent_for_trailing_slash(auth_client, user):
    with patch(DELAY):
        auth_client.post(reverse("company-ingest"), {"url": "https://acme.com"}, format="json")
        auth_client.post(reverse("company-ingest"), {"url": "https://acme.com/"}, format="json")

    assert Company.objects.filter(owner=user).count() == 1


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data",
        "http://127.0.0.1:6379",
        "http://localhost/admin",
        "http://[::1]/",
        "https://acme.com:8080",
        "https://user:pw@acme.com",
        "ftp://acme.com",
    ],
)
def test_ingest_rejects_internal_network_urls(auth_client, user, url):
    with patch(DELAY) as delay:
        response = auth_client.post(reverse("company-ingest"), {"url": url}, format="json")
    assert response.status_code == 400
    assert "url" in response.json()
    delay.assert_not_called()
    assert not Company.objects.filter(owner=user).exists()


# --------------------------------------------------------------------------- reprocess
def test_reprocess_resets_status_and_enqueues(auth_client, company):
    company.status = Company.ProcessingStatus.FAILED
    company.last_error = "timeout"
    company.save()

    with patch(DELAY) as delay:
        response = auth_client.post(reverse("company-reprocess", args=[company.id]))

    assert response.status_code == 202
    company.refresh_from_db()
    assert (company.status, company.last_error) == (Company.ProcessingStatus.PENDING, "")
    delay.assert_called_once_with(company.id)


# --------------------------------------------------------------------------- list filters
@pytest.fixture
def scored_companies(user, make_company):
    def scored(url, score, band):
        c = make_company(user, url=url)
        BuyerReadinessScore.objects.create(company=c, score=score, readiness_band=band)
        return c

    return {
        "hot": scored("https://hot.com", 85, "hot"),
        "warm": scored("https://warm.com", 65, "warm"),
        "park": scored("https://park.com", 20, "park"),
    }


def _ids(response):
    return [row["id"] for row in response.json()]


def test_list_filters_by_min_and_max_readiness(auth_client, scored_companies):
    response = auth_client.get(reverse("company-list"), {"min_readiness": 60, "max_readiness": 80})
    assert _ids(response) == [scored_companies["warm"].id]


def test_list_filters_by_band(auth_client, scored_companies):
    response = auth_client.get(reverse("company-list"), {"readiness_band": "HOT"})
    assert _ids(response) == [scored_companies["hot"].id]


def test_list_orders_by_readiness_descending(auth_client, scored_companies):
    response = auth_client.get(reverse("company-list"), {"ordering": "-readiness"})
    assert _ids(response) == [scored_companies[k].id for k in ("hot", "warm", "park")]


def test_list_orders_by_readiness_ascending(auth_client, scored_companies):
    response = auth_client.get(reverse("company-list"), {"ordering": "readiness"})
    assert _ids(response) == [scored_companies[k].id for k in ("park", "warm", "hot")]


def test_list_ignores_malformed_filters(auth_client, scored_companies):
    response = auth_client.get(reverse("company-list"), {"min_readiness": "abc", "ordering": "owner__password"})
    assert response.status_code == 200
    assert len(response.json()) == 3


def test_ingest_400_message_matches_contract_for_private_address(auth_client):
    response = auth_client.post(reverse("company-ingest"), {"url": "http://10.0.0.1"}, format="json")
    assert response.status_code == 400
    assert response.json() == {"url": ["This URL points to a private or local network address and can't be analyzed."]}


@pytest.mark.parametrize(
    "url,message",
    [
        ("ftp://acme.com", "Only http:// and https:// URLs are supported."),
        ("https://user:pw@acme.com", "Remove the username or password from the URL."),
        ("https://acme.com:6379", "Custom ports aren't supported. Use the site's normal address."),
    ],
)
def test_ingest_400_message_text_matches_contract(auth_client, url, message):
    response = auth_client.post(reverse("company-ingest"), {"url": url}, format="json")
    assert response.status_code == 400
    assert response.json() == {"url": [message]}
