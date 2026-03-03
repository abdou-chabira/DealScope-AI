import json
from typing import Any

from django.conf import settings
from openai import OpenAI


def _client(api_key: str | None = None) -> OpenAI | None:
    resolved_key = (api_key or "").strip() or settings.OPENAI_API_KEY
    if not resolved_key:
        return None
    return OpenAI(api_key=resolved_key)


def _json_completion(prompt: str, fallback: dict[str, Any], api_key: str | None = None) -> dict[str, Any]:
    client = _client(api_key)
    if client is None:
        return fallback

    completion = client.responses.create(
        model=settings.OPENAI_MODEL,
        input=prompt,
        temperature=0.2,
    )
    text = completion.output_text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return fallback


def generate_company_summary(name: str, description: str, industry: str, api_key: str | None = None) -> dict[str, Any]:
    fallback = {
        "summary": f"{name} is a company in the {industry} space.",
        "target_audience": "B2B teams",
        "revenue_model": "Subscription",
        "strengths": ["Clear value proposition", "Focused positioning"],
    }
    prompt = (
        "Return JSON only with keys: summary, target_audience, revenue_model, strengths. "
        f"Company: {name}. Industry: {industry}. Description: {description}"
    )
    return _json_completion(prompt, fallback, api_key)


def detect_competitors(name: str, description: str, api_key: str | None = None) -> list[dict[str, str]]:
    fallback = [
        {"name": "Competitor A", "website": "", "reason": "Similar target market"},
        {"name": "Competitor B", "website": "", "reason": "Overlapping product category"},
        {"name": "Competitor C", "website": "", "reason": "Competes on feature set"},
        {"name": "Competitor D", "website": "", "reason": "Same buyer persona"},
        {"name": "Competitor E", "website": "", "reason": "Similar pricing model"},
    ]
    prompt = (
        "Return JSON only as {\"competitors\":[{\"name\":\"\",\"website\":\"\",\"reason\":\"\"}]}. "
        "Provide exactly 5 competitors. "
        f"Company: {name}. Description: {description}"
    )
    data = _json_completion(prompt, {"competitors": fallback}, api_key)
    competitors = data.get("competitors", fallback)
    return competitors[:5]


def generate_sales_insights(name: str, description: str, industry: str, api_key: str | None = None) -> dict[str, Any]:
    fallback = {
        "pain_points": ["Manual workflows", "Low visibility into ROI", "Slow execution"],
        "likely_objections": ["Budget", "Implementation effort"],
        "budget_tier": "mid-market",
        "buying_signals": ["Hiring in sales", "Scaling GTM team"],
    }
    prompt = (
        "Return JSON only with keys: pain_points, likely_objections, budget_tier, buying_signals. "
        f"Company: {name}. Industry: {industry}. Description: {description}"
    )
    return _json_completion(prompt, fallback, api_key)


def generate_outreach_messages(
    name: str,
    summary: str,
    pain_points: list[str],
    api_key: str | None = None,
) -> list[dict[str, str]]:
    fallback = [
        {
            "message_type": "cold_email",
            "subject": f"Idea to accelerate {name} sales research",
            "body": f"Hi team, based on your profile ({summary}), we can help reduce manual research around {', '.join(pain_points[:2])}. Open to a quick chat?",
        },
        {
            "message_type": "linkedin",
            "subject": "",
            "body": f"Hi, noticed what {name} is building. We help teams solve {', '.join(pain_points[:2])}. Happy to share a short idea if relevant.",
        },
        {
            "message_type": "follow_up",
            "subject": f"Following up: {name} growth ops",
            "body": "Circling back in case this is useful — I can share a 3-point plan tailored to your current GTM priorities.",
        },
    ]
    prompt = (
        "Return JSON only as {\"messages\":[{\"message_type\":\"cold_email|linkedin|follow_up\",\"subject\":\"\",\"body\":\"\"}]}. "
        "Provide exactly 3 messages (cold_email, linkedin, follow_up). "
        f"Company: {name}. Summary: {summary}. Pain points: {pain_points}"
    )
    data = _json_completion(prompt, {"messages": fallback}, api_key)
    messages = data.get("messages", fallback)
    return messages[:3]
