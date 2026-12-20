"""Scraper helpers: parsing, heuristics, and never-raise fetching."""

from unittest.mock import MagicMock, patch

import pytest
import requests

from apps.common.services import scraper

GET = "apps.common.services.scraper.requests.get"

PAGE = """
<html><head><title> Acme — Payments </title>
<meta name="description" content=" Online payment platform ">
<script>var hidden = "do not include";</script><style>.x{}</style></head>
<body><h1>Get paid faster</h1><p>First paragraph.</p>
<a href="/pricing">See plans</a><a href="https://acme.com/jobs/">Join us</a>
<script src="https://cdn.shopify.com/s.js"></script></body></html>
"""


def ok_response(text):
    response = MagicMock(text=text)
    response.raise_for_status.return_value = None
    return response


@pytest.mark.parametrize(
    "text,industry",
    [
        ("Modern payment rails", "fintech"),
        ("Patient scheduling for clinics", "healthtech"),
        ("A cosy bakery", "unknown"),
        ("", "unknown"),
    ],
)
def test_detect_industry(text, industry):
    assert scraper.detect_industry(text) == industry


def test_detect_tech_stack():
    assert scraper.detect_tech_stack(PAGE) == ["shopify"]
    assert scraper.detect_tech_stack("<div>wp-content next.js</div>") == ["react", "wordpress"]


def test_extract_visible_text_strips_scripts_and_limits():
    text = scraper.extract_visible_text(PAGE)
    assert "Get paid faster" in text and "do not include" not in text
    assert len(scraper.extract_visible_text(PAGE, limit=10)) == 10


@pytest.mark.parametrize(
    "html,expected",
    [
        (PAGE, "Get paid faster"),
        ("<title> Only title </title>", "Only title"),
        ("<p>nothing</p>", ""),
        ("<h1>" + "x" * 300 + "</h1>", "x" * 255),
    ],
)
def test_extract_headline(html, expected):
    assert scraper.extract_headline(html) == expected


def test_extract_meta_description():
    assert scraper.extract_meta_description(PAGE) == "Online payment platform"
    assert scraper.extract_meta_description("<meta name='description'>") == ""


def test_find_internal_link_matches_href_or_text_and_resolves_relative():
    assert scraper.find_internal_link("https://acme.com", PAGE, ["pricing"]) == "https://acme.com/pricing"
    assert scraper.find_internal_link("https://acme.com", PAGE, ["join us"]) == "https://acme.com/jobs/"
    assert scraper.find_internal_link("https://acme.com", PAGE, ["blog"]) is None


def test_fetch_html_returns_body_with_timeout_and_user_agent():
    with patch(GET, return_value=ok_response("<p>hi</p>")) as get:
        assert scraper.fetch_html("https://acme.com", timeout=5) == "<p>hi</p>"
    get.assert_called_once_with("https://acme.com", timeout=5, headers=scraper.DEFAULT_HEADERS)


@pytest.mark.parametrize("error", [requests.ConnectionError(), requests.Timeout(), requests.HTTPError("404")])
def test_fetch_html_never_raises(error):
    with patch(GET, side_effect=error):
        assert scraper.fetch_html("https://acme.com") is None


def test_fetch_html_skips_empty_url():
    with patch(GET) as get:
        assert scraper.fetch_html("") is None
    get.assert_not_called()


def test_scrape_company_profile():
    with patch(GET, return_value=ok_response(PAGE)):
        profile = scraper.scrape_company_profile("https://www.acme.com")

    assert profile == {
        "name": "Acme — Payments",
        "description": "Online payment platform",
        "industry": "fintech",
        "tech_stack": ["shopify"],
    }


def test_scrape_company_profile_falls_back_to_domain_and_paragraph():
    with patch(GET, return_value=ok_response("<html><body><p>Learning for students</p></body></html>")):
        profile = scraper.scrape_company_profile("https://www.learnly.io")

    assert profile["name"] == "learnly.io"
    assert profile["description"] == "Learning for students"
    assert profile["industry"] == "edtech"


def test_scrape_company_profile_raises_on_http_error():
    response = ok_response("")
    response.raise_for_status.side_effect = requests.HTTPError("500")
    with patch(GET, return_value=response), pytest.raises(requests.HTTPError):
        scraper.scrape_company_profile("https://acme.com")
