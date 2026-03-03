from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup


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
