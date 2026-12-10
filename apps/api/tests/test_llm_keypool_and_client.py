import json
import logging

import httpx
import pytest
from pydantic import BaseModel

from app.cache import app_cache
from app.config.settings import Settings
from app.llm.client import OpenAIClient
from app.llm.keypool import KeyPool, KeyStatusError, ProviderUnavailable


class _DummyOutput(BaseModel):
    ticker: str
    score: int


def test_keypool_round_robin_and_429_failover(caplog):
    now = [100.0]
    pool = KeyPool(
        "OPENAI",
        keys=["mock-openai-alpha", "mock-openai-beta", "mock-openai-gamma"],
        time_fn=lambda: now[0],
    )

    seen_keys = []

    def _fn(api_key: str, key_num: int) -> str:
        seen_keys.append((key_num, api_key))
        if key_num == 1:
            raise KeyStatusError(429, "rate limited")
        return f"ok-{key_num}"

    with caplog.at_level(logging.WARNING):
        res = pool.execute_with_failover(_fn, max_attempts=3)

    assert res == "ok-2"
    assert seen_keys == [(1, "mock-openai-alpha"), (2, "mock-openai-beta")]
    # Secrets must never appear in logs
    assert "mock-openai-alpha" not in caplog.text
    assert "key#1" in caplog.text

    # Next call skips cooling key#1 and picks key#3
    k_num, k_val = pool.next_key()
    assert k_num == 3
    assert k_val == "mock-openai-gamma"

    # Advance 61s -> key#1 recovers from 60s 429 cooldown
    now[0] += 61.0
    assert pool.next_key() == (1, "mock-openai-alpha")


def test_keypool_401_cools_for_600s_and_raises_when_all_cooling():
    now = [50.0]
    pool = KeyPool("OPENAI", keys=["mock-key-one"], time_fn=lambda: now[0])
    dur = pool.mark_cooling(1, 401)
    assert dur == 600.0

    with pytest.raises(ProviderUnavailable) as exc_info:
        pool.next_key()
    assert exc_info.value.code == "UPSTREAM_UNAVAILABLE"
    assert exc_info.value.status_code == 503

    now[0] += 599.0
    with pytest.raises(ProviderUnavailable):
        pool.next_key()

    now[0] += 2.0
    assert pool.next_key() == (1, "mock-key-one")


def test_openai_client_failover_repair_retry_and_cache():
    app_cache.clear()
    call_log = []

    def handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("Authorization", "")
        call_log.append(auth)
        # 1st call: key-1 returns 429
        if len(call_log) == 1:
            return httpx.Response(429, json={"error": "rate_limit"})
        # 2nd call: key-2 returns malformed JSON -> triggers 1 repair retry
        if len(call_log) == 2:
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": '{"ticker": "INFY.NS", "score": "not_an_int"}'}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 20},
                },
            )
        # 3rd call: repair retry returns valid JSON
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps({"ticker": "INFY.NS", "score": 88})}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 15},
            },
        )

    transport = httpx.MockTransport(handler)
    settings = Settings(
        _env_file=None,
        openai_api_key_1="mock-openai-k1",
        openai_api_key_2="mock-openai-k2",
        openai_model_fast="gpt-4o-mini",
        llm_max_output_tokens=500,
    )
    client = OpenAIClient(settings=settings, transport=transport)

    res1 = client.generate_structured(
        system_prompt="Return ticker and integer score.",
        user_prompt="Analyze INFY.NS",
        response_model=_DummyOutput,
        tier="fast",
        temperature=0.0,
    )
    assert res1.data == _DummyOutput(ticker="INFY.NS", score=88)
    assert res1.cache_hit is False
    assert len(call_log) == 3
    assert call_log[0] == "Bearer mock-openai-k1"
    assert call_log[1] == "Bearer mock-openai-k2"

    # Second identical call hits llm_cache with 0 extra HTTP calls
    res2 = client.generate_structured(
        system_prompt="Return ticker and integer score.",
        user_prompt="Analyze INFY.NS",
        response_model=_DummyOutput,
        tier="fast",
        temperature=0.0,
    )
    assert res2.cache_hit is True
    assert res2.data == _DummyOutput(ticker="INFY.NS", score=88)
    assert len(call_log) == 3
