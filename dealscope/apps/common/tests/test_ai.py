"""AI service: provider fallback chain and validation of untrusted LLM output."""

import json
from unittest.mock import patch

import pytest
from django.test import override_settings

from apps.common.services import ai

PRIMARY = "apps.common.services.ai._openai_client"
FALLBACK = "apps.common.services.ai._fallback_client"
DEFAULT = {"source": "default"}


@pytest.fixture
def no_providers():
    with patch(PRIMARY, return_value=None), patch(FALLBACK, return_value=None):
        yield


# --------------------------------------------------------------------------- client selection
def test_openai_client_none_when_disabled_or_no_key():
    with override_settings(OPENAI_API_KEY=""):
        assert ai._openai_client("sk-user", allow_openai=False) is None
        assert ai._openai_client("   ") is None
    with override_settings(OPENAI_API_KEY="sk-global"):
        assert ai._openai_client(None, allow_openai=False) is None


def test_openai_client_prefers_user_key_over_global():
    with override_settings(OPENAI_API_KEY="sk-global"), patch("apps.common.services.ai.OpenAI") as openai:
        ai._openai_client("sk-user")
        ai._openai_client("")
    assert [c.kwargs["api_key"] for c in openai.call_args_list] == ["sk-user", "sk-global"]


def test_fallback_client_uses_configured_base_url():
    with (
        override_settings(FALLBACK_AI_API_KEY="gsk", FALLBACK_AI_BASE_URL="https://llm.example/v1"),
        patch("apps.common.services.ai.OpenAI") as openai,
    ):
        ai._fallback_client()
    openai.assert_called_once_with(api_key="gsk", base_url="https://llm.example/v1")


def test_fallback_client_none_without_key():
    with override_settings(FALLBACK_AI_API_KEY=""):
        assert ai._fallback_client() is None


# --------------------------------------------------------------------------- fallback chain
def test_primary_success_short_circuits(fake_llm_client):
    primary, fallback = fake_llm_client('{"source": "primary"}'), fake_llm_client('{"source": "fallback"}')
    with patch(PRIMARY, return_value=primary), patch(FALLBACK, return_value=fallback):
        assert ai._json_completion("p", DEFAULT) == {"source": "primary"}
    fallback.responses.create.assert_not_called()


@pytest.mark.parametrize("primary_output", ["not json", TimeoutError("slow")])
def test_falls_back_when_primary_fails(fake_llm_client, primary_output):
    with (
        patch(PRIMARY, return_value=fake_llm_client(primary_output)),
        patch(FALLBACK, return_value=fake_llm_client('{"source": "fallback"}')),
    ):
        assert ai._json_completion("p", DEFAULT) == {"source": "fallback"}


def test_returns_default_when_all_providers_fail(fake_llm_client):
    with (
        patch(PRIMARY, return_value=fake_llm_client(RuntimeError("401"))),
        patch(FALLBACK, return_value=fake_llm_client("```json oops")),
    ):
        assert ai._json_completion("p", DEFAULT) == DEFAULT


def test_returns_default_when_no_provider_configured(no_providers):
    assert ai._json_completion("p", DEFAULT) == DEFAULT


# --------------------------------------------------------------------------- public helpers
def test_summary_fallback_mentions_company(no_providers):
    result = ai.generate_company_summary("Acme", "desc", "fintech")
    assert "Acme" in result["summary"] and "fintech" in result["summary"]
    assert set(result) == {"summary", "target_audience", "revenue_model", "strengths"}


def test_detect_competitors_caps_at_five(fake_llm_client):
    payload = json.dumps({"competitors": [{"name": f"C{i}", "website": "", "reason": ""} for i in range(8)]})
    with patch(PRIMARY, return_value=fake_llm_client(payload)), patch(FALLBACK, return_value=None):
        assert [c["name"] for c in ai.detect_competitors("Acme", "d")] == ["C0", "C1", "C2", "C3", "C4"]


def test_detect_competitors_default_has_five(no_providers):
    assert len(ai.detect_competitors("Acme", "d")) == 5


def test_extract_intent_signals_truncates_page_text_in_prompt(fake_llm_client):
    client = fake_llm_client('{"signals": []}')
    with patch(PRIMARY, return_value=client), patch(FALLBACK, return_value=None):
        ai.extract_intent_signals("Acme", "A" * 10_000, "B" * 10_000)
    prompt = client.responses.create.call_args.kwargs["input"]
    assert prompt.count("A") <= 2500 + 10 and prompt.count("B") <= 1200 + 10


def test_extract_intent_signals_caps_and_handles_null(fake_llm_client):
    many = json.dumps({"signals": [{"title": str(i)} for i in range(15)]})
    with patch(PRIMARY, return_value=fake_llm_client(many, '{"signals": null}')), patch(FALLBACK, return_value=None):
        assert len(ai.extract_intent_signals("Acme", "t")) == 10
        assert ai.extract_intent_signals("Acme", "t") == []


def test_summarize_competitor_change_falls_back_on_empty_summary(fake_llm_client):
    with patch(PRIMARY, return_value=fake_llm_client('{"summary": ""}')), patch(FALLBACK, return_value=None):
        assert ai.summarize_competitor_change("Rival", "a", "b") == "Website content changed since the last snapshot."


def test_outreach_normalises_and_filters_llm_messages(fake_llm_client):
    payload = json.dumps(
        {
            "messages": [
                {"persona_type": " CEO ", "message_type": "Cold_Email", "subject": "s" * 400, "body": "hi"},
                {"persona_type": "cfo", "message_type": "cold_email", "body": "invalid persona"},
                {"persona_type": "revops", "message_type": "sms", "body": "invalid type"},
                {"message_type": "linkedin", "body": "persona defaults to vp_sales"},
            ]
        }
    )
    with patch(PRIMARY, return_value=fake_llm_client(payload)), patch(FALLBACK, return_value=None):
        messages = ai.generate_outreach_messages("Acme", "summary", ["pain"])

    assert [(m["persona_type"], m["message_type"]) for m in messages] == [
        ("ceo", "cold_email"),
        ("vp_sales", "linkedin"),
    ]
    assert len(messages[0]["subject"]) == 255


def test_outreach_uses_default_set_when_llm_returns_nothing_valid(fake_llm_client):
    with (
        patch(PRIMARY, return_value=fake_llm_client('{"messages": [{"persona_type": "cfo"}]}')),
        patch(FALLBACK, return_value=None),
    ):
        messages = ai.generate_outreach_messages("Acme", "summary", [])

    assert len(messages) == 9
    assert {(m["persona_type"], m["message_type"]) for m in messages} == {
        (p, t) for p in ("ceo", "vp_sales", "revops") for t in ("cold_email", "linkedin", "follow_up")
    }
    assert "pipeline execution bottlenecks" in messages[0]["body"]


# --------------------------------------------------------------------------- known defects
@pytest.mark.xfail(
    strict=True,
    raises=AttributeError,
    reason="DEFECT: valid JSON that isn't an object (e.g. a list) crashes callers using .get()",
)
def test_non_object_json_falls_back_to_default(fake_llm_client):
    with patch(PRIMARY, return_value=fake_llm_client('[{"name": "x"}]')), patch(FALLBACK, return_value=None):
        assert len(ai.detect_competitors("Acme", "d")) == 5


@pytest.mark.xfail(
    strict=True,
    raises=TypeError,
    reason="DEFECT: {'competitors': null} from the LLM raises instead of using the default",
)
def test_null_competitors_falls_back_to_default(fake_llm_client):
    with patch(PRIMARY, return_value=fake_llm_client('{"competitors": null}')), patch(FALLBACK, return_value=None):
        assert len(ai.detect_competitors("Acme", "d")) == 5


@pytest.mark.xfail(
    strict=True, raises=AttributeError, reason="DEFECT: non-dict items in 'messages' crash outreach normalisation"
)
def test_outreach_ignores_non_dict_items(fake_llm_client):
    with patch(PRIMARY, return_value=fake_llm_client('{"messages": ["hello"]}')), patch(FALLBACK, return_value=None):
        assert len(ai.generate_outreach_messages("Acme", "s", [])) == 9
