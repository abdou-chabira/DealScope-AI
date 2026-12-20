import pytest
from django.test import override_settings
from django.urls import reverse

pytestmark = pytest.mark.django_db

ENFORCED = "Content-Security-Policy"
REPORT_ONLY = "Content-Security-Policy-Report-Only"


@pytest.mark.parametrize("name", ["home", "login", "account-settings"])
def test_html_pages_carry_enforced_csp(client, user, name):
    client.force_login(user)
    response = client.get(reverse(name))
    assert response.status_code == 200
    policy = response[ENFORCED]
    assert "script-src 'self'" in policy
    assert "object-src 'none'" in policy
    assert "frame-ancestors 'none'" in policy
    assert REPORT_ONLY not in response


def test_json_api_gets_no_csp(auth_client):
    response = auth_client.get(reverse("company-list"))
    assert ENFORCED not in response and REPORT_ONLY not in response


@override_settings(CSP_REPORT_ONLY=True)
def test_report_only_switch(client):
    response = client.get(reverse("home"))
    assert REPORT_ONLY in response
    assert ENFORCED not in response


@pytest.mark.parametrize(
    "report_only,debug,warns",
    [(True, False, True), (True, True, False), (False, False, False)],
)
def test_startup_warns_when_csp_is_report_only_outside_debug(settings, caplog, report_only, debug, warns):
    from django.apps import apps

    settings.CSP_REPORT_ONLY = report_only
    settings.DEBUG = debug
    with caplog.at_level("WARNING", logger="apps.common.apps"):
        apps.get_app_config("common").ready()
    assert any("CSP_REPORT_ONLY" in r.getMessage() for r in caplog.records) is warns
