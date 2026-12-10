import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Literal, Optional, Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.config.settings import Settings, get_settings
from app.db.client import get_supabase_client
from app.llm.cache import (
    compute_llm_cache_hash,
    get_cached_llm_output,
    set_cached_llm_output,
)
from app.llm.keypool import KeyPool, KeyStatusError, ProviderUnavailable

logger = logging.getLogger(__name__)

ModelTier = Literal["fast", "strong"]
TModel = TypeVar("TModel", bound=BaseModel)

OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"


@dataclass
class LLMCallResult:
    """Result envelope returned by OpenAI structured or text calls."""

    data: Any
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    cache_hit: bool
    key_label: str


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    fence_match = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", text, flags=re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    return text


def log_ai_activity(
    agent: str,
    action: str,
    model: str,
    summary: str,
    user_id: Optional[str] = None,
    request_id: Optional[str] = None,
    tokens_in: int = 0,
    tokens_out: int = 0,
    latency_ms: int = 0,
    cache_hit: bool = False,
    status: str = "ok",
) -> None:
    """Persist metadata-only AI activity row to ops activity ring buffer + Supabase (no secrets)."""
    try:
        from app.ops.activity import record_activity

        record_activity(
            user_id=user_id,
            request_id=request_id,
            agent=agent,
            action=action,
            model=model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency_ms,
            cache_hit=cache_hit,
            status=status,  # type: ignore[arg-type]
            summary=summary,
        )
        return
    except Exception as exc:
        logger.debug("record_activity fallback skipped: %s", exc)

    client = get_supabase_client()
    if client is None:
        return
    try:
        client.table("ai_activity_log").insert(
            {
                "user_id": user_id,
                "request_id": request_id or "",
                "agent": agent,
                "action": action,
                "model": model,
                "tokens_in": int(tokens_in),
                "tokens_out": int(tokens_out),
                "latency_ms": int(latency_ms),
                "cache_hit": bool(cache_hit),
                "status": status,
                "summary": summary[:400],
            }
        ).execute()
    except Exception as exc:
        logger.debug("ai_activity_log insert skipped: %s", exc)


class OpenAIClient:
    """OpenAI Chat Completions wrapper with key-pool failover, JSON validation, repair retry, and cache."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        key_pool: Optional[KeyPool] = None,
        transport: Optional[httpx.BaseTransport] = None,
        timeout_seconds: float = 25.0,
    ) -> None:
        self._settings = settings or get_settings()
        self._pool = key_pool or KeyPool("OPENAI", keys=self._settings.openai_keys)
        self._transport = transport
        self._timeout = timeout_seconds

    @property
    def is_configured(self) -> bool:
        return self._pool.size > 0

    def resolve_model(self, tier: ModelTier) -> str:
        if tier == "strong":
            return (self._settings.openai_model_strong or "gpt-4o").strip()
        return (self._settings.openai_model_fast or "gpt-4o-mini").strip()

    def _post_chat(
        self,
        api_key: str,
        key_num: int,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        client_kwargs: Dict[str, Any] = {"timeout": self._timeout}
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        with httpx.Client(**client_kwargs) as client:
            resp = client.post(OPENAI_CHAT_URL, headers=headers, json=payload)

        if resp.status_code in (401, 429) or 500 <= resp.status_code < 600:
            raise KeyStatusError(resp.status_code, f"OpenAI key#{key_num} returned HTTP {resp.status_code}")
        resp.raise_for_status()
        return resp.json()

    def _call_raw(
        self,
        model: str,
        messages: list[Dict[str, str]],
        temperature: float = 0.0,
        json_mode: bool = True,
        max_tokens: Optional[int] = None,
    ) -> tuple[str, int, int, str]:
        cap = min(
            max_tokens or self._settings.llm_max_output_tokens,
            self._settings.llm_max_output_tokens,
        )
        clamped_temp = max(0.0, min(0.3, float(temperature)))
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": clamped_temp,
            "max_tokens": cap,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        key_used = "key#0"

        def _do(api_key: str, key_num: int) -> Dict[str, Any]:
            nonlocal key_used
            key_used = f"key#{key_num}"
            return self._post_chat(api_key, key_num, payload)

        body = self._pool.execute_with_failover(_do, max_attempts=3)
        choices = body.get("choices") or []
        content = ""
        if choices:
            content = str((choices[0].get("message") or {}).get("content") or "")
        usage = body.get("usage") or {}
        tokens_in = int(usage.get("prompt_tokens") or 0)
        tokens_out = int(usage.get("completion_tokens") or 0)
        return content, tokens_in, tokens_out, key_used

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[TModel],
        tier: ModelTier = "fast",
        temperature: float = 0.0,
        use_cache: bool = True,
        max_tokens: Optional[int] = None,
        agent_name: str = "llm",
        action_name: str = "structured_json",
    ) -> LLMCallResult:
        """Call OpenAI with JSON mode, Pydantic validation, one repair retry, and `llm_cache`."""
        model = self.resolve_model(tier)
        schema_name = response_model.__name__
        cache_hash = compute_llm_cache_hash(model, system_prompt, user_prompt, schema_name)
        start = time.perf_counter()

        if use_cache and temperature == 0.0:
            cached = get_cached_llm_output(cache_hash)
            if cached is not None:
                try:
                    parsed = response_model.model_validate(cached)
                    latency_ms = int((time.perf_counter() - start) * 1000)
                    logger.info(
                        "llm_call agent=%s model=%s cache_hit=true latency_ms=%d",
                        agent_name,
                        model,
                        latency_ms,
                    )
                    return LLMCallResult(
                        data=parsed,
                        model=model,
                        tokens_in=0,
                        tokens_out=0,
                        latency_ms=latency_ms,
                        cache_hit=True,
                        key_label="cache",
                    )
                except ValidationError:
                    pass

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        raw_text, tok_in, tok_out, key_label = self._call_raw(
            model=model,
            messages=messages,
            temperature=temperature,
            json_mode=True,
            max_tokens=max_tokens,
        )

        last_err: Optional[Exception] = None
        parsed_obj: Optional[TModel] = None

        for attempt in range(2):
            try:
                raw_json = json.loads(_strip_json_fences(raw_text))
                parsed_obj = response_model.model_validate(raw_json)
                break
            except (json.JSONDecodeError, ValidationError, TypeError) as exc:
                last_err = exc
                if attempt == 0:
                    repair_messages = [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                        {"role": "assistant", "content": raw_text},
                        {
                            "role": "user",
                            "content": (
                                f"Your previous JSON output failed schema validation ({exc}). "
                                "Return ONLY valid JSON matching the required schema."
                            ),
                        },
                    ]
                    raw_text, r_in, r_out, key_label = self._call_raw(
                        model=model,
                        messages=repair_messages,
                        temperature=0.0,
                        json_mode=True,
                        max_tokens=max_tokens,
                    )
                    tok_in += r_in
                    tok_out += r_out

        if parsed_obj is None:
            raise ValueError(f"LLM output failed {schema_name} validation after retry: {last_err}")

        if use_cache and temperature == 0.0:
            set_cached_llm_output(cache_hash, model, parsed_obj.model_dump())

        latency_ms = int((time.perf_counter() - start) * 1000)
        logger.info(
            "llm_call agent=%s action=%s model=%s %s tokens_in=%d tokens_out=%d latency_ms=%d cache_hit=false",
            agent_name,
            action_name,
            model,
            key_label,
            tok_in,
            tok_out,
            latency_ms,
        )
        return LLMCallResult(
            data=parsed_obj,
            model=model,
            tokens_in=tok_in,
            tokens_out=tok_out,
            latency_ms=latency_ms,
            cache_hit=False,
            key_label=key_label,
        )

    def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "fast",
        temperature: float = 0.0,
        max_tokens: Optional[int] = None,
        agent_name: str = "llm",
    ) -> LLMCallResult:
        """Plain text generation (e.g., guardrail rewrite-once)."""
        model = self.resolve_model(tier)
        start = time.perf_counter()
        raw_text, tok_in, tok_out, key_label = self._call_raw(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
            json_mode=False,
            max_tokens=max_tokens,
        )
        latency_ms = int((time.perf_counter() - start) * 1000)
        logger.info(
            "llm_text agent=%s model=%s %s tokens_in=%d tokens_out=%d latency_ms=%d",
            agent_name,
            model,
            key_label,
            tok_in,
            tok_out,
            latency_ms,
        )
        return LLMCallResult(
            data=raw_text.strip(),
            model=model,
            tokens_in=tok_in,
            tokens_out=tok_out,
            latency_ms=latency_ms,
            cache_hit=False,
            key_label=key_label,
        )


def get_openai_client(settings: Optional[Settings] = None) -> OpenAIClient:
    return OpenAIClient(settings=settings or get_settings())
