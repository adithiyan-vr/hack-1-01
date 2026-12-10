import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.config.settings import Settings, get_settings
from app.guardrails.guard import enforce_guardrails
from app.llm.client import OpenAIClient, get_openai_client, log_ai_activity

logger = logging.getLogger(__name__)

MAX_ADJ_PP = 10.0


class _ForecastAdjustLLMOutput(BaseModel):
    adjustment_pp: float = Field(default=0.0)
    reason: str = Field(default="not applied")


def adjust_forecast(
    ticker: str,
    baseline_probability: float,
    features: Dict[str, float],
    *,
    verified_claims: Optional[List[str]] = None,
    shield_flags: Optional[List[str]] = None,
    settings: Optional[Settings] = None,
    llm_client: Optional[OpenAIClient] = None,
) -> Dict[str, Any]:
    """
    M3-08 bounded LLM forecast adjustment hook.

    Returns `{"adjustment_pp": float in [-10, 10], "reason": str}`.
    Never outputs a free probability; code clamps adjustment_pp to [-10, +10]
    and caller clamps final probability to [0.05, 0.95].
    If LLM is unavailable, returns 0 pp with reason "not applied".
    """
    cfg = settings or get_settings()
    client = llm_client or get_openai_client(cfg)

    if not client.is_configured:
        return {
            "adjustment_pp": 0.0,
            "reason": "not applied (quant baseline)",
        }

    claims_txt = "\n".join(f"- {c}" for c in (verified_claims or [])[:6]) or "None provided."
    flags_txt = ", ".join(shield_flags or []) or "None"
    feat_txt = ", ".join(f"{k}={v:.4f}" for k, v in features.items())

    system_prompt = (
        "You are a calibrated quantitative research assistant. "
        "Given a baseline 20-trading-day outperformance probability, quantitative features, "
        "verified claims, and any Shield manipulation flags, suggest a bounded adjustment_pp "
        "strictly between -10 and +10 percentage points. "
        "If Shield flags indicate unverified rumours or manipulation, do NOT increase probability "
        "(return 0 or small negative adjustment). "
        "Use neutral, non-advisory phrasing ('model-estimated'). "
        "Return JSON: {\"adjustment_pp\": number, \"reason\": \"concise 1-sentence reason\"}."
    )
    user_prompt = (
        f"Ticker: {ticker}\n"
        f"Baseline probability: {baseline_probability:.4f}\n"
        f"Features: {feat_txt}\n"
        f"Shield flags: {flags_txt}\n"
        f"Verified claims:\n{claims_txt}"
    )

    try:
        res = client.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=_ForecastAdjustLLMOutput,
            tier="fast",
            temperature=0.0,
            agent_name="forecast",
            action_name="forecast_adjust",
        )
        raw_pp = float(res.data.adjustment_pp)
        clamped_pp = round(max(-MAX_ADJ_PP, min(MAX_ADJ_PP, raw_pp)), 1)
        guarded = enforce_guardrails(
            res.data.reason,
            llm_client=client,
            agent_name="forecast",
        )
        reason = guarded.text if guarded.passed else f"Bounded adjustment {clamped_pp:+.1f} pp applied."
        log_ai_activity(
            agent="forecast",
            action="forecast_adjust",
            model=res.model,
            summary=f"{ticker} LLM adjustment {clamped_pp:+.1f} pp",
            tokens_in=res.tokens_in,
            tokens_out=res.tokens_out,
            latency_ms=res.latency_ms,
            cache_hit=res.cache_hit,
        )
        return {"adjustment_pp": clamped_pp, "reason": reason[:280]}
    except Exception as exc:
        logger.warning("Forecast LLM adjustment failed for %s: %s", ticker, exc)
        return {"adjustment_pp": 0.0, "reason": "not applied"}
