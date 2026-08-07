from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup


DEFAULT_HEADERS = {"User-Agent": "DealScopeBot/1.0"}


INDUSTRY_HINTS = {
    "fintech": ["payment", "bank", "finance", "lending"],
    "healthtech": ["health", "medical", "clinic", "patient"],
    "ecommerce": ["shop", "store", "cart", "checkout"],
    "saas": ["platform", "software", "workflow", "automation"],
    "edtech": ["learning", "education", "students", "course"],
}

TECH_HINTS = {
    "react": ["react", "next.js"],
    "wordpress": ["wp-content", "wordpress"],
    "shopify": ["cdn.shopify", "shopify"],
    "hubspot": ["hs-scripts", "hubspot"],
    "segment": ["segment.com", "analytics.js"],
}


def scrape_company_profile(url: str) -> dict:
    response = requests.get(url, timeout=15, headers={"User-Agent": "DealScopeBot/1.0"})
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    title = (soup.title.string or "").strip() if soup.title else ""
    meta_description = ""
    meta_tag = soup.find("meta", attrs={"name": "description"})
    if meta_tag and meta_tag.get("content"):
        meta_description = meta_tag.get("content").strip()

    paragraph = ""
    p_tag = soup.find("p")
    if p_tag:
        paragraph = p_tag.get_text(" ", strip=True)

    description = meta_description or paragraph or title
    industry = detect_industry(description)
    tech_stack = detect_tech_stack(response.text)

    parsed = urlparse(url)
    inferred_name = parsed.netloc.replace("www.", "")

    return {
        "name": title[:255] or inferred_name,
        "description": description,
        "industry": industry,
        "tech_stack": tech_stack,
    }


def detect_industry(text: str) -> str:
    lowered = text.lower()
    for industry, keywords in INDUSTRY_HINTS.items():
        if any(word in lowered for word in keywords):
            return industry
    return "unknown"


def detect_tech_stack(html: str) -> list[str]:
    lowered = html.lower()
    detected = [stack for stack, keywords in TECH_HINTS.items() if any(word in lowered for word in keywords)]
    return detected


def fetch_html(url: str, timeout: int = 15) -> str | None:
    """Fetch a page and return its raw HTML, or None on any failure.

    Collectors and competitor tracking call this against arbitrary third-party
    pages, so it must never raise — a missing careers page or a flaky competitor
    site should simply yield no signal rather than break the pipeline.
    """
    if not url:
        return None
    try:
        response = requests.get(url, timeout=timeout, headers=DEFAULT_HEADERS)
        response.raise_for_status()
        return response.text
    except Exception:
        return None


def extract_visible_text(html: str, limit: int = 6000) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    return text[:limit]


def extract_headline(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    if h1:
        return h1.get_text(" ", strip=True)[:255]
    if soup.title and soup.title.string:
        return soup.title.string.strip()[:255]
    return ""


def extract_meta_description(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    meta_tag = soup.find("meta", attrs={"name": "description"})
    if meta_tag and meta_tag.get("content"):
        return meta_tag.get("content").strip()
    return ""


def find_internal_link(base_url: str, html: str, keywords: list[str]) -> str | None:
    """Return the first internal link whose href or anchor text matches a keyword."""
    soup = BeautifulSoup(html, "html.parser")
    for anchor in soup.find_all("a", href=True):
        haystack = f"{anchor['href']} {anchor.get_text(' ', strip=True)}".lower()
        if any(keyword in haystack for keyword in keywords):
            return urljoin(base_url, anchor["href"])
    return None
