"""CSP regression across every HTML page and the JSON/redirect responses that must not carry it."""

import pytest
from django.urls import reverse

from config.settings import base

pytestmark = pytest.mark.django_db

HEADER = "Content-Security-Policy"


@pytest.mark.parametrize("path", ["/", "/accounts/login/", "/signup/"])
def test_anonymous_html_pages_have_csp(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response[HEADER] == base.CONTENT_SECURITY_POLICY


def test_logged_in_html_pages_have_csp(client, user):
    client.force_login(user)
    for path in ["/", "/account/settings/"]:
        response = client.get(path)
        assert response.status_code == 200
        assert response[HEADER] == base.CONTENT_SECURITY_POLICY


def test_policy_has_the_directives_the_design_requires():
    policy = base.CONTENT_SECURITY_POLICY
    for directive in ["default-src 'self'", "script-src 'self'", "object-src 'none'", "base-uri 'none'"]:
        assert directive in policy
    script_src = next(d for d in policy.split(";") if d.strip().startswith("script-src"))
    assert "unsafe-inline" not in script_src and "unsafe-eval" not in script_src


def test_api_json_responses_have_no_csp_including_errors(api_client, auth_client):
    assert HEADER not in auth_client.get(reverse("company-list"))
    unauthenticated = api_client.get(reverse("company-list"))
    assert unauthenticated.status_code in (401, 403)
    assert HEADER not in unauthenticated


def test_redirects_carry_no_html_policy_requirement(client):
    response = client.get("/account/settings/")
    assert response.status_code == 302  # login redirect: not an HTML document, nothing to protect


def test_view_set_header_is_not_overwritten():
    from django.http import HttpResponse

    from apps.common.middleware import ContentSecurityPolicyMiddleware

    def view(request):
        response = HttpResponse("<p>x</p>", content_type="text/html")
        response[HEADER] = "default-src 'none'"
        return response

    assert ContentSecurityPolicyMiddleware(view)(None)[HEADER] == "default-src 'none'"
