import logging
import re
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, Field

from app.config.settings import Settings, get_settings
from app.llm.client import OpenAIClient, get_openai_client

logger = logging.getLogger(__name__)

_SECTOR_KEYWORDS = {
    "it": "IT",
    "tech": "IT",
    "software": "IT",
    "bank": "Financials",
    "financial": "Financials",
    "nbfc": "Financials",
    "auto": "Auto",
    "energy": "Energy",
    "oil": "Energy",
    "fmcg": "FMCG",
    "pharma": "Healthcare",
    "health": "Healthcare",
    "metal": "Metals",
    "steel": "Metals",
    "telecom": "Telecom",
    "industrial": "Industrials",
    "utilities": "Utilities",
    "materials": "Materials",
    "cement": "Materials",
}


class _StressSpecLLM(BaseModel):
    type: Literal["market_fall", "sector", "rate_hike", "replay"]
    drop_pct: Optional[float] = None
    bps: Optional[float] = None
    sector: Optional[str] = None
    shock_pct: Optional[float] = None
    scenario: Optional[str] = None


def _deterministic_parse(scenario_text: str) -> Dict[str, Any]:
    text = (scenario_text or "").strip().lower()
    if any(k in text for k in ("2020", "covid", "pandemic", "crash replay")):
        return {"type": "replay", "params": {"scenario": "covid_2020"}}

    if any(k in text for k in ("rate", "repo", "rbi", "bps", "hike")):
        m_bps = re.search(r"(\d+(?:\.\d+)?)\s*bps", text)
        if m_bps:
            bps = float(m_bps.group(1))
        else:
            m_pct = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
            bps = float(m_pct.group(1)) * 100.0 if m_pct else 25.0
        bps = max(5.0, min(bps, 300.0))
        return {"type": "rate_hike", "params": {"bps": bps}}

    m_num = re.search(r"(-?\d+(?:\.\d+)?)\s*%", text)
    mag = abs(float(m_num.group(1))) if m_num else 10.0
    mag = max(1.0, min(mag, 60.0))

    for kw, sec_name in _SECTOR_KEYWORDS.items():
        if re.search(rf"\b{kw}", text):
            sign = 1.0 if ("rally" in text or "rise" in text or "gain" in text or "+" in text) else -1.0
            return {"type": "sector", "params": {"sector": sec_name, "shock_pct": round(sign * mag, 2)}}

    return {"type": "market_fall", "params": {"drop_pct": mag}}


def parse_stress_scenario(
    scenario_text: str,
    *,
    settings: Optional[Settings] = None,
    llm_client: Optional[OpenAIClient] = None,
) -> Dict[str, Any]:
    """
    M3-12 natural-language stress parser called by Risk Engine (`app/risk/engine.py`).

    Returns `{"type": "market_fall|sector|rate_hike|replay", "params": {...}}`.
    """
    raw = (scenario_text or "").strip()
    if not raw:
        return {"type": "market_fall", "params": {"drop_pct": 10.0}}

    cfg = settings or get_settings()
    client = llm_client or get_openai_client(cfg)
    if client.is_configured:
        try:
            res = client.generate_structured(
                system_prompt=(
                    "Parse the Indian equity stress-test prompt into one deterministic scenario spec. "
                    "Types: market_fall (set drop_pct 1..60), rate_hike (set bps 5..300), "
                    "sector (set sector e.g. IT/Financials/Energy/Auto/FMCG/Healthcare/Metals and shock_pct -60..60), "
                    "or replay (set scenario='covid_2020'). "
                    "Return JSON: {\"type\": \"...\", \"drop_pct\": null, \"bps\": null, \"sector\": null, \"shock_pct\": null, \"scenario\": null}."
                ),
                user_prompt=raw[:400],
                response_model=_StressSpecLLM,
                tier="fast",
                temperature=0.0,
                agent_name="risk",
                action_name="parse_stress",
            )
            spec = res.data
            if spec.type == "replay":
                return {"type": "replay", "params": {"scenario": "covid_2020"}}
            if spec.type == "rate_hike":
                bps = max(5.0, min(300.0, abs(float(spec.bps or 25.0))))
                return {"type": "rate_hike", "params": {"bps": bps}}
            if spec.type == "sector" and spec.sector:
                sec = spec.sector.strip()
                shock = float(spec.shock_pct if spec.shock_pct is not None else -10.0)
                shock = max(-60.0, min(60.0, shock))
                return {"type": "sector", "params": {"sector": sec, "shock_pct": round(shock, 2)}}
            drop = max(1.0, min(60.0, abs(float(spec.drop_pct or 10.0))))
            return {"type": "market_fall", "params": {"drop_pct": drop}}
        except Exception as exc:
            logger.debug("NL stress parser LLM fallback: %s", exc)

    return _deterministic_parse(raw)
