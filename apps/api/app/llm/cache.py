import hashlib
import json
import logging
from typing import Any, Dict, Optional

from app.cache import app_cache
from app.db.client import get_supabase_client

logger = logging.getLogger(__name__)

LLM_CACHE_TTL_SECONDS = 7 * 24 * 3600  # 7 days per ARCHITECTURE §5


def compute_llm_cache_hash(
    model: str,
    system_prompt: str,
    user_input: str,
    schema_name: str = "",
) -> str:
    """Compute deterministic SHA-256 cache key for an LLM request."""
    payload = json.dumps(
        {
            "model": model,
            "system": system_prompt,
            "input": user_input,
            "schema": schema_name,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def get_cached_llm_output(input_hash: str) -> Optional[Dict[str, Any]]:
    """Read cached LLM JSON output from in-process cache or Supabase `llm_cache`."""
    mem_val = app_cache.get(f"llm:{input_hash}")
    if isinstance(mem_val, dict):
        return mem_val

    client = get_supabase_client()
    if client is not None:
        try:
            res = (
                client.table("llm_cache")
                .select("output")
                .eq("input_hash", input_hash)
                .limit(1)
                .execute()
            )
            if res.data and isinstance(res.data[0].get("output"), dict):
                output = res.data[0]["output"]
                app_cache.set(f"llm:{input_hash}", output, LLM_CACHE_TTL_SECONDS)
                return output
        except Exception as exc:
            logger.debug("Supabase llm_cache read skipped: %s", exc)
    return None


def set_cached_llm_output(input_hash: str, model: str, output: Dict[str, Any]) -> None:
    """Store LLM JSON output in both in-process TTL cache and Supabase `llm_cache`."""
    app_cache.set(f"llm:{input_hash}", output, LLM_CACHE_TTL_SECONDS)
    client = get_supabase_client()
    if client is not None:
        try:
            client.table("llm_cache").upsert(
                {
                    "input_hash": input_hash,
                    "model": model,
                    "output": output,
                }
            ).execute()
        except Exception as exc:
            logger.debug("Supabase llm_cache write skipped: %s", exc)
