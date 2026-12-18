from apps.common.services import scraper

PAGE = """
<html><head><title>Acme</title><meta name="description" content="Payment software">
<script src="https://js.hs-scripts.com/1.js"></script></head>
<body><h1>Get paid faster</h1><a href="/about">About</a>
<a href="/company/careers">We're hiring</a><script>secret()</script></body></html>
"""


def test_extracts_headline_and_description():
    assert scraper.extract_headline(PAGE) == "Get paid faster"
    assert scraper.extract_meta_description(PAGE) == "Payment software"


def test_headline_falls_back_to_title():
    assert scraper.extract_headline("<title> Acme </title><p>x</p>") == "Acme"


def test_visible_text_leaves_out_scripts():
    assert "secret" not in scraper.extract_visible_text(PAGE)


def test_finds_the_careers_link_as_absolute_url():
    link = scraper.find_internal_link("https://acme.test", PAGE, ["careers"])
    assert link == "https://acme.test/company/careers"
    assert scraper.find_internal_link("https://acme.test", PAGE, ["pricing"]) is None


def test_detects_industry_and_tech():
    assert scraper.detect_industry("Payment software") == "fintech"
    assert scraper.detect_industry("Nothing known") == "unknown"
    assert scraper.detect_tech_stack(PAGE) == ["hubspot"]


def test_unreachable_page_returns_none():
    assert scraper.fetch_html("https://acme.test") is None
    assert scraper.fetch_html("") is None
