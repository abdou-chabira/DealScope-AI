"""Scraper helpers: parsing, heuristics, and never-raise fetching."""

from unittest.mock import patch

import pytest
import requests

from apps.common.services import scraper
from apps.common.services.safe_fetch import FetchResult, UnsafeURLError

SAFE_GET = "apps.common.services.scraper.safe_get"

PAGE = """
<html><head><title> Acme — Payments </title>
<meta name="description" content=" Online payment platform ">
<script>var hidden = "do not include";</script><style>.x{}</style></head>
<body><h1>Get paid faster</h1><p>First paragraph.</p>
<a href="/pricing">See plans</a><a href="https://acme.com/jobs/">Join us</a>
<script src="https://cdn.shopify.com/s.js"></script></body></html>
"""


def ok_result(text, url="https://acme.com"):
    return FetchResult(url=url, status_code=200, content_type="text/html", text=text)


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


def test_find_internal_link_accepts_subdomains_and_www_variants():
    html = '<a href="https://jobs.acme.com/x#frag">Careers</a>'
    assert scraper.find_internal_link("https://acme.com", html, ["careers"]) == "https://jobs.acme.com/x"
    html = '<a href="https://acme.com/pricing">Pricing</a>'
    assert scraper.find_internal_link("https://www.acme.com", html, ["pricing"]) == "https://acme.com/pricing"


@pytest.mark.parametrize(
    "href",
    [
        "https://evil.com/pricing",
        "https://acme.com.evil.com/pricing",
        "https://notacme.com/pricing",
        "https://acme.io/pricing",
        "http://169.254.169.254/pricing",
        "javascript:pricing()",
        "ftp://acme.com/pricing",
    ],
)
def test_find_internal_link_rejects_foreign_and_unsafe_links(href):
    assert scraper.find_internal_link("https://acme.com", f'<a href="{href}">Pricing</a>', ["pricing"]) is None


def test_find_internal_link_skips_rejected_match_for_next_one():
    html = '<a href="https://evil.com/pricing">Pricing</a><a href="/plans">Pricing plans</a>'
    assert scraper.find_internal_link("https://acme.com", html, ["pricing"]) == "https://acme.com/plans"


def test_fetch_html_returns_body_with_timeout():
    with patch(SAFE_GET, return_value=ok_result("<p>hi</p>")) as get:
        assert scraper.fetch_html("https://acme.com", timeout=5) == "<p>hi</p>"
    get.assert_called_once_with("https://acme.com", timeout=(5, 5))


@pytest.mark.parametrize(
    "error",
    [
        requests.ConnectionError(),
        requests.Timeout(),
        requests.HTTPError("404"),
        UnsafeURLError("blocked"),
        ValueError(),
    ],
)
def test_fetch_html_never_raises(error):
    with patch(SAFE_GET, side_effect=error):
        assert scraper.fetch_html("https://acme.com") is None


def test_fetch_html_skips_empty_url():
    with patch(SAFE_GET) as get:
        assert scraper.fetch_html("") is None
    get.assert_not_called()


def test_scrape_company_profile():
    with patch(SAFE_GET, return_value=ok_result(PAGE)):
        profile = scraper.scrape_company_profile("https://www.acme.com")

    assert profile == {
        "name": "Acme — Payments",
        "description": "Online payment platform",
        "industry": "fintech",
        "tech_stack": ["shopify"],
    }


def test_scrape_company_profile_falls_back_to_domain_and_paragraph():
    with patch(SAFE_GET, return_value=ok_result("<html><body><p>Learning for students</p></body></html>")):
        profile = scraper.scrape_company_profile("https://www.learnly.io")

    assert profile["name"] == "learnly.io"
    assert profile["description"] == "Learning for students"
    assert profile["industry"] == "edtech"


def test_scrape_company_profile_cleans_hostile_title():
    html = "<title>Evil\x00 \n  Co " + "x" * 400 + "</title><p>d</p>"
    with patch(SAFE_GET, return_value=ok_result(html)):
        name = scraper.scrape_company_profile("https://acme.com")["name"]
    assert "\x00" not in name and "\n" not in name and len(name) == 255


def test_scrape_company_profile_propagates_fetch_errors():
    with patch(SAFE_GET, side_effect=UnsafeURLError("blocked")), pytest.raises(UnsafeURLError):
        scraper.scrape_company_profile("https://acme.com")
    with patch(SAFE_GET, side_effect=requests.HTTPError("500")), pytest.raises(requests.HTTPError):
        scraper.scrape_company_profile("https://acme.com")
