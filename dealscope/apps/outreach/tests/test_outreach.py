"""Outreach messages: replacement semantics and tenant-scoped API with persona filter."""

import pytest
from django.urls import reverse

from apps.outreach.models import OutreachMessage
from apps.outreach.services import replace_outreach_messages

pytestmark = pytest.mark.django_db


def test_replace_outreach_messages_replaces_and_defaults(company):
    replace_outreach_messages(company, [{"body": "old"}])
    replace_outreach_messages(company, [{"body": "new", "subject": "s" * 300}])

    message = OutreachMessage.objects.get(company=company)
    assert message.body == "new"
    assert len(message.subject) == 255
    assert (message.persona_type, message.message_type) == ("vp_sales", "cold_email")


def test_replace_outreach_messages_cleans_caps_and_coerces(company):
    replace_outreach_messages(
        company,
        [
            {
                "persona_type": "<img src=x>",
                "message_type": "nope",
                "subject": "Hi\x00\nthere " + "s" * 300,
                "body": "b\x07" + "x" * 5000,
            },
            {"persona_type": ["ceo"], "message_type": None, "subject": None, "body": None},
        ],
    )

    first, second = OutreachMessage.objects.filter(company=company).order_by("id")
    assert (first.persona_type, first.message_type) == ("vp_sales", "cold_email")
    assert "\x00" not in first.subject and "\n" not in first.subject and len(first.subject) == 255
    assert "\x07" not in first.body and len(first.body) == 4000
    assert (second.persona_type, second.subject, second.body) == ("vp_sales", "", "")


def test_outreach_api_is_tenant_scoped_and_filters_by_persona(auth_client, company, foreign_company):
    replace_outreach_messages(
        company,
        [
            {"persona_type": "ceo", "message_type": "cold_email", "body": "ceo"},
            {"persona_type": "revops", "message_type": "linkedin", "body": "revops"},
        ],
    )
    replace_outreach_messages(
        foreign_company, [{"persona_type": "ceo", "message_type": "cold_email", "body": "secret"}]
    )

    url = reverse("company-outreach", args=[company.id])
    assert sorted(m["body"] for m in auth_client.get(url).json()) == ["ceo", "revops"]
    assert [m["body"] for m in auth_client.get(url, {"persona": "ceo"}).json()] == ["ceo"]
    assert auth_client.get(reverse("company-outreach", args=[foreign_company.id])).json() == []


def test_outreach_requires_authentication(api_client):
    assert api_client.get(reverse("company-outreach", args=[1])).status_code in (401, 403)
