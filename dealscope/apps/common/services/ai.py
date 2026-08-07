import json
import logging
from typing import Any

from django.conf import settings
from openai import OpenAI


logger = logging.getLogger(__name__)


def _openai_client(api_key: str | None = None, allow_openai: bool = True) -> OpenAI | None:
    if not allow_openai:
        return None
    resolved_key = (api_key or "").strip() or settings.OPENAI_API_KEY
    if not resolved_key:
        return None
    return OpenAI(api_key=resolved_key)


def _fallback_client() -> OpenAI | None:
    fallback_key = settings.FALLBACK_AI_API_KEY.strip()
    if not fallback_key:
        return None
    return OpenAI(api_key=fallback_key, base_url=settings.FALLBACK_AI_BASE_URL)


def _try_json_completion(client: OpenAI, model: str, prompt: str) -> dict[str, Any] | None:
    try:
        completion = client.responses.create(
            model=model,
            input=prompt,
            temperature=0.2,
        )
        text = completion.output_text.strip()
        return json.loads(text)
    except Exception as exc:  # noqa: BLE001 - we want graceful provider fallback
        logger.warning("AI completion failed for model '%s': %s", model, exc)
        return None


def _json_completion(
    prompt: str,
    fallback: dict[str, Any],
    api_key: str | None = None,
    allow_openai: bool = True,
) -> dict[str, Any]:
    primary_client = _openai_client(api_key, allow_openai=allow_openai)
    if primary_client is not None:
        primary_response = _try_json_completion(primary_client, settings.OPENAI_MODEL, prompt)
        if primary_response is not None:
            return primary_response

    fallback_client = _fallback_client()
    if fallback_client is not None:
        fallback_response = _try_json_completion(fallback_client, settings.FALLBACK_AI_MODEL, prompt)
        if fallback_response is not None:
            return fallback_response

    return fallback


def generate_company_summary(
    name: str,
    description: str,
    industry: str,
    api_key: str | None = None,
    allow_openai: bool = True,
) -> dict[str, Any]:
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
    return _json_completion(prompt, fallback, api_key, allow_openai=allow_openai)


def detect_competitors(
    name: str,
    description: str,
    api_key: str | None = None,
    allow_openai: bool = True,
) -> list[dict[str, str]]:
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
    data = _json_completion(prompt, {"competitors": fallback}, api_key, allow_openai=allow_openai)
    competitors = data.get("competitors", fallback)
    return competitors[:5]


def generate_sales_insights(
    name: str,
    description: str,
    industry: str,
    api_key: str | None = None,
    allow_openai: bool = True,
) -> dict[str, Any]:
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
    return _json_completion(prompt, fallback, api_key, allow_openai=allow_openai)


def extract_intent_signals(
    name: str,
    page_text: str,
    careers_text: str = "",
    api_key: str | None = None,
    allow_openai: bool = True,
) -> list[dict[str, Any]]:
    """Extract concrete, recent buyer-intent signals from scraped page text."""
    fallback: dict[str, Any] = {"signals": []}
    prompt = (
        "Return JSON only as {\"signals\":[{\"kind\":\"hiring|funding|leadership|product_launch|expansion|other\","
        "\"title\":\"\",\"description\":\"\",\"weight\":1}]}. "
        "Extract concrete, recent buyer-intent signals for this company that are clearly supported by the text "
        "(e.g. active hiring, funding raised, new leadership, product launch, market expansion). "
        "weight is an integer 1-10 for how strong the buying signal is. Do not invent signals. Return an empty list if none. "
        f"Company: {name}. Homepage text: {page_text[:2500]}. Careers text: {careers_text[:1200]}"
    )
    data = _json_completion(prompt, fallback, api_key, allow_openai=allow_openai)
    signals = data.get("signals", []) or []
    return signals[:10]


def summarize_competitor_change(
    name: str,
    before_text: str,
    after_text: str,
    api_key: str | None = None,
    allow_openai: bool = True,
) -> str:
    """Summarize what changed on a competitor's site in one concise sentence."""
    fallback = {"summary": "Website content changed since the last snapshot."}
    prompt = (
        "Return JSON only with key summary: one concise sentence describing the most important change "
        "on this competitor's website (positioning, pricing, product, or messaging). "
        f"Competitor: {name}. Before: {before_text[:1200]}. After: {after_text[:1200]}"
    )
    data = _json_completion(prompt, fallback, api_key, allow_openai=allow_openai)
    return (data.get("summary") or fallback["summary"]).strip()


def generate_outreach_messages(
    name: str,
    summary: str,
    pain_points: list[str],
    api_key: str | None = None,
    allow_openai: bool = True,
) -> list[dict[str, str]]:
    primary_pain = ", ".join(pain_points[:2]) if pain_points else "pipeline execution bottlenecks"
    fallback = [
        {
            "persona_type": "ceo",
            "message_type": "cold_email",
            "subject": f"{name}: quick idea to improve revenue efficiency",
            "body": f"Hi, I looked at {name} ({summary}). We help leadership teams reduce go-to-market inefficiencies around {primary_pain} while improving forecast confidence. Open to a 15-minute discussion?",
        },
        {
            "persona_type": "ceo",
            "message_type": "linkedin",
            "subject": "",
            "body": f"Impressed by what {name} is building. We help CEOs improve GTM clarity and execution in areas like {primary_pain}. Happy to share a short idea if useful.",
        },
        {
            "persona_type": "ceo",
            "message_type": "follow_up",
            "subject": f"Following up: {name} strategic GTM leverage",
            "body": "Following up in case this is relevant — I can share a concise benchmark on where similar companies unlocked faster commercial execution.",
        },
        {
            "persona_type": "vp_sales",
            "message_type": "cold_email",
            "subject": f"Idea to improve {name} pipeline conversion",
            "body": f"Hi, based on {name}'s positioning, we can help sales teams reduce friction around {primary_pain} and improve meeting-to-opportunity conversion. Worth a quick chat?",
        },
        {
            "persona_type": "vp_sales",
            "message_type": "linkedin",
            "subject": "",
            "body": f"We help VP Sales teams fix pipeline leakage tied to {primary_pain}. If useful, I can share a 3-step playbook tailored to {name}.",
        },
        {
            "persona_type": "vp_sales",
            "message_type": "follow_up",
            "subject": f"Following up: {name} pipeline acceleration",
            "body": "Circling back — happy to share examples of how similar teams improved pipeline velocity without adding rep overhead.",
        },
        {
            "persona_type": "revops",
            "message_type": "cold_email",
            "subject": f"{name}: RevOps idea for cleaner GTM execution",
            "body": f"Hi, we help RevOps teams standardize workflows and improve visibility around {primary_pain}, leading to better attribution and forecasting. Open to comparing notes?",
        },
        {
            "persona_type": "revops",
            "message_type": "linkedin",
            "subject": "",
            "body": f"Quick thought for {name}: we help RevOps teams remove process debt tied to {primary_pain} and improve handoff consistency. Happy to share details.",
        },
        {
            "persona_type": "revops",
            "message_type": "follow_up",
            "subject": f"Following up: RevOps workflow quality at {name}",
            "body": "Following up in case this helps — I can send a short checklist to diagnose workflow and data quality gaps in GTM ops.",
        },
    ]
    prompt = (
        "Return JSON only as {\"messages\":[{\"persona_type\":\"ceo|vp_sales|revops\",\"message_type\":\"cold_email|linkedin|follow_up\",\"subject\":\"\",\"body\":\"\"}]}. "
        "Provide exactly 9 messages total: for each persona (ceo, vp_sales, revops), include one cold_email, one linkedin, and one follow_up. "
        f"Company: {name}. Summary: {summary}. Pain points: {pain_points}"
    )
    data = _json_completion(prompt, {"messages": fallback}, api_key, allow_openai=allow_openai)
    messages = data.get("messages", fallback)
    normalized_messages: list[dict[str, str]] = []
    valid_personas = {"ceo", "vp_sales", "revops"}
    valid_message_types = {"cold_email", "linkedin", "follow_up"}

    for message in messages:
        persona_type = (message.get("persona_type") or "vp_sales").strip().lower()
        message_type = (message.get("message_type") or "cold_email").strip().lower()
        if persona_type not in valid_personas or message_type not in valid_message_types:
            continue
        normalized_messages.append(
            {
                "persona_type": persona_type,
                "message_type": message_type,
                "subject": (message.get("subject") or "")[:255],
                "body": message.get("body", ""),
            }
        )

    if not normalized_messages:
        return fallback
    return normalized_messages[:9]
