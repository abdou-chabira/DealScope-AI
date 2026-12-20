"""Shared pytest fixtures for DealScope. Add reusable fixtures here."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.companies.models import Company


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(username="alice", password="pw-alice-123")


@pytest.fixture
def other_user(db):
    return get_user_model().objects.create_user(username="mallory", password="pw-mallory-123")


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def company(user):
    return Company.objects.create(
        owner=user,
        name="example.com",
        url="https://example.com",
        status=Company.ProcessingStatus.COMPLETED,
    )
