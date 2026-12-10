import httpx

from app.config.settings import Settings
from app.guardrails.guard import (
    DISCLAIMER_TEXT,
    SAFE_FALLBACK_TEXT,
    enforce_guardrails,
    lint_outbound_text,
)
from app.llm.client import OpenAIClient


def test_guardrail_blocks_guaranteed_and_advice_phrases():
    for bad_text in [
        "This stock offers guaranteed returns over the next month.",
        "It is a sure shot multibagger opportunity, buy now!",
        "You should buy RELIANCE.NS immediately.",
    ]:
        res = lint_outbound_text(bad_text)
        assert res.passed is False
        assert len(res.violations) >= 1


def test_guardrail_rewrite_once_succeeds_with_clean_llm_output():
    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "The model-estimated probability of outperformance is 58% based on historical momentum."
                        }
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20},
            },
        )

    client = OpenAIClient(
        settings=Settings(_env_file=None, openai_api_key_1="mock-openai-k1", openai_model_fast="gpt-4o-mini"),
        transport=httpx.MockTransport(handler),
    )

    outcome = enforce_guardrails(
        "This stock has a 58% guaranteed chance of beating the market, buy now!",
        llm_client=client,
        allowed_numbers=[58.0],
        attach_disclaimer=True,
    )
    assert outcome.passed is True
    assert outcome.action == "rewritten"
    assert "guaranteed" not in outcome.text.lower()
    assert DISCLAIMER_TEXT in outcome.text


def test_guardrail_falls_back_to_safe_template_when_rewrite_still_violates_or_no_llm():
    # No LLM available -> safe template fallback
    outcome_no_llm = enforce_guardrails("Guaranteed 100% return on this tip!")
    assert outcome_no_llm.passed is False
    assert outcome_no_llm.action == "replaced"
    assert outcome_no_llm.text == SAFE_FALLBACK_TEXT

    # LLM rewrite still contains banned phrase -> safe template fallback
    def bad_rewrite_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Still a sure shot buy now!"}}],
                "usage": {"prompt_tokens": 30, "completion_tokens": 10},
            },
        )

    client = OpenAIClient(
        settings=Settings(_env_file=None, openai_api_key_1="mock-openai-k1"),
        transport=httpx.MockTransport(bad_rewrite_handler),
    )
    outcome_bad = enforce_guardrails("You should buy this guaranteed winner!", llm_client=client)
    assert outcome_bad.passed is False
    assert outcome_bad.action == "replaced"
    assert outcome_bad.text == SAFE_FALLBACK_TEXT


def test_guardrail_catches_number_mismatch_and_unverified_url():
    res_num = lint_outbound_text("Beta is 2.50 with vol 14.2%", allowed_numbers=[0.94, 14.2])
    assert res_num.passed is False
    assert res_num.number_mismatch is True

    res_url = lint_outbound_text(
        "Read more at https://evil-phish.example.com/tip",
        allowed_urls=["https://www.nseindia.com/"],
    )
    assert res_url.passed is False
    assert res_url.leakage_found is True
