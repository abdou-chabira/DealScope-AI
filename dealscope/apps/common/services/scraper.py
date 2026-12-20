import logging
from urllib.parse import urldefrag, urljoin, urlparse

from bs4 import BeautifulSoup
from celery.exceptions import SoftTimeLimitExceeded

from apps.common.text import clean_text

from .safe_fetch import UnsafeURLError, safe_get

logger = logging.getLogger(__name__)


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
    """Fetch and profile a company site. Raises on any fetch failure (the pipeline must fail)."""
    result = safe_get(url)
    soup = BeautifulSoup(result.text, "html.parser")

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
    description = clean_text(description, 5000)
    industry = detect_industry(description)
    tech_stack = detect_tech_stack(result.text)

    parsed = urlparse(url)
    inferred_name = parsed.netloc.replace("www.", "")

    return {
        "name": clean_text(title, 255, single_line=True) or inferred_name,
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
        return safe_get(url, timeout=(5, timeout)).text
    except UnsafeURLError as exc:
        logger.info("Blocked outbound fetch to %s: %s", url, exc)
        return None
    except SoftTimeLimitExceeded:
        raise
    except Exception as exc:
        logger.debug("Fetch failed for %s: %s", url, exc)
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


def _same_site(base_url: str, candidate_url: str) -> bool:
    """Same host, or a subdomain of the base host (leading ``www.`` ignored)."""
    base_host = (urlparse(base_url).hostname or "").rstrip(".").lower().removeprefix("www.")
    cand_host = (urlparse(candidate_url).hostname or "").rstrip(".").lower()
    if not base_host or not cand_host:
        return False
    return cand_host == base_host or cand_host.endswith("." + base_host)


def find_internal_link(base_url: str, html: str, keywords: list[str]) -> str | None:
    """Return the first same-site link whose href or anchor text matches a keyword.

    Links to other sites are skipped so a scraped page can't steer our fetches elsewhere.
    """
    soup = BeautifulSoup(html, "html.parser")
    for anchor in soup.find_all("a", href=True):
        haystack = f"{anchor['href']} {anchor.get_text(' ', strip=True)}".lower()
        if not any(keyword in haystack for keyword in keywords):
            continue
        candidate, _fragment = urldefrag(urljoin(base_url, anchor["href"].strip()))
        if urlparse(candidate).scheme in {"http", "https"} and _same_site(base_url, candidate):
            return candidate
    return None
