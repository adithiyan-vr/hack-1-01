import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from app.citations.verifier import ClaimItem, EvidenceItem, verify_claims
from app.config.settings import Settings, get_settings
from app.guardrails.guard import enforce_guardrails
from app.llm.client import OpenAIClient, get_openai_client
from app.market.adapters import fetch_history_df
from app.market.nifty50 import NIFTY_50_COMPANIES

logger = logging.getLogger(__name__)


class SectorRankItem(BaseModel):
    sector: str
    avg_return_20d_pct: float
    sample_count: int


class MarketAnalysisResult(BaseModel):
    regime: Literal["bullish", "bearish", "sideways"]
    nifty_close: float
    sma_50: float
    sma_200: float
    momentum_20d_pct: float
    vol_20d_pct: float
    breadth_pct: float
    sector_ranks: List[SectorRankItem] = Field(default_factory=list)
    summary: str
    claims: List[ClaimItem] = Field(default_factory=list)
    evidence: List[EvidenceItem] = Field(default_factory=list)


def _close_series(df: pd.DataFrame) -> pd.Series:
    if df is None or df.empty:
        return pd.Series(dtype=float)
    col = "Close" if "Close" in df.columns else "close"
    if col not in df.columns:
        return pd.Series(dtype=float)
    return pd.to_numeric(df[col], errors="coerce").dropna()


class MarketAnalysisAgent:
    """Computes deterministic market regime, breadth, momentum, vol, and sector ranks."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm_client: Optional[OpenAIClient] = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._llm = llm_client or get_openai_client(self._settings)

    def analyze(
        self,
        *,
        nifty_df: Optional[pd.DataFrame] = None,
        constituent_dfs: Optional[Dict[str, pd.DataFrame]] = None,
    ) -> MarketAnalysisResult:
        idx_df = nifty_df if nifty_df is not None else fetch_history_df("^NSEI", period="1y")
        close = _close_series(idx_df)
        if len(close) < 25:
            raise ValueError("Insufficient NIFTY 50 history for market analysis")

        latest_close = round(float(close.iloc[-1]), 2)
        sma_50 = round(float(close.tail(50).mean()), 2)
        sma_200 = round(float(close.tail(200).mean()), 2)
        base_20 = float(close.iloc[-21]) if len(close) >= 21 else float(close.iloc[0])
        momentum_20d = round(((latest_close - base_20) / base_20) * 100.0, 2) if base_20 else 0.0

        rets = close.pct_change().dropna().tail(20)
        vol_20d = round(float(rets.std(ddof=1) * np.sqrt(252) * 100.0), 2) if len(rets) >= 2 else 0.0

        # Breadth & sector ranks across sampled NIFTY 50 tickers (or provided constituent_dfs)
        if constituent_dfs is not None:
            meta_by_ticker = {c["ticker"]: c["sector"] for c in NIFTY_50_COMPANIES}
            sample_companies = [
                {"ticker": t, "sector": meta_by_ticker.get(t, "Equity")}
                for t in constituent_dfs.keys()
            ]
        else:
            sample_companies = NIFTY_50_COMPANIES[:15]

        above_20dma = 0
        sampled_count = 0
        sector_returns: Dict[str, List[float]] = {}

        for comp in sample_companies:
            t = comp["ticker"]
            sec = comp["sector"]
            try:
                df = (
                    constituent_dfs[t]
                    if constituent_dfs is not None
                    else fetch_history_df(t, period="3mo")
                )
                sc = _close_series(df)
                if len(sc) < 21:
                    continue
                sampled_count += 1
                sma20 = float(sc.tail(20).mean())
                if float(sc.iloc[-1]) > sma20:
                    above_20dma += 1
                ret20 = ((float(sc.iloc[-1]) - float(sc.iloc[-21])) / float(sc.iloc[-21])) * 100.0
                sector_returns.setdefault(sec, []).append(ret20)
            except Exception:
                continue

        breadth_pct = round((above_20dma / sampled_count) * 100.0, 1) if sampled_count > 0 else 50.0
        sector_ranks = sorted(
            [
                SectorRankItem(
                    sector=sec,
                    avg_return_20d_pct=round(float(np.mean(vals)), 2),
                    sample_count=len(vals),
                )
                for sec, vals in sector_returns.items()
            ],
            key=lambda x: x.avg_return_20d_pct,
            reverse=True,
        )

        # Deterministic regime rule (docs/AGENTS.md)
        if latest_close > sma_50 and momentum_20d > 1.0:
            regime: Literal["bullish", "bearish", "sideways"] = "bullish"
        elif latest_close < sma_50 and momentum_20d < -1.0:
            regime = "bearish"
        else:
            regime = "sideways"

        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        ev_id = str(uuid.uuid4())
        passage = (
            f"NIFTY 50 closed at {latest_close:.2f} vs 50-DMA {sma_50:.2f} and 200-DMA {sma_200:.2f}; "
            f"20d base close {base_20:.2f}, 20d volatility {vol_20d:.2f}%, breadth {breadth_pct:.1f}%."
        )[:300]
        ev = EvidenceItem(
            id=ev_id,
            source_type="price_data",
            title="NIFTY 50 Index & Constituents Quantitative Snapshot",
            url="https://www.nseindia.com/",
            retrieved_at=now_iso,
            page=1,
            passage=passage,
            source_text=passage,
        )

        raw_claims = [
            ClaimItem(
                id=str(uuid.uuid4()),
                type="computed",
                text=f"NIFTY 50 20-day momentum is {momentum_20d:+.2f}% (regime: {regime}).",
                evidence_ids=[ev_id],
                formula="((latest_close - base_20) / base_20) * 100",
                inputs={"latest_close": latest_close, "base_20": base_20},
            )
        ]
        if sampled_count > 0:
            raw_claims.append(
                ClaimItem(
                    id=str(uuid.uuid4()),
                    type="computed",
                    text=f"Sampled market breadth is {breadth_pct:.1f}% above 20-DMA.",
                    evidence_ids=[ev_id],
                    formula="(above_20dma / sampled_count) * 100",
                    inputs={"above_20dma": above_20dma, "sampled_count": sampled_count},
                )
            )
        ver = verify_claims(raw_claims, [ev])

        det_summary = (
            f"NIFTY 50 is in a {regime} regime at {latest_close:.2f} (50-DMA {sma_50:.2f}, "
            f"20-day momentum {momentum_20d:+.2f}%, annualized 20d volatility {vol_20d:.2f}%, "
            f"breadth {breadth_pct:.1f}%)."
        )
        summary = det_summary
        if self._llm.is_configured:
            try:
                phrased = self._llm.generate_text(
                    system_prompt=(
                        "Phrase this market regime snapshot into 1-2 plain educational sentences. "
                        "Keep every number exact. No investment advice."
                    ),
                    user_prompt=det_summary,
                    tier="fast",
                    temperature=0.0,
                    agent_name="market",
                )
                guarded = enforce_guardrails(
                    str(phrased.data),
                    allowed_numbers=[latest_close, sma_50, momentum_20d, vol_20d, breadth_pct, 20.0, 50.0],
                    agent_name="market",
                )
                if guarded.passed:
                    summary = guarded.text
            except Exception as exc:
                logger.debug("MarketAnalysisAgent LLM phrasing fallback: %s", exc)

        return MarketAnalysisResult(
            regime=regime,
            nifty_close=latest_close,
            sma_50=sma_50,
            sma_200=sma_200,
            momentum_20d_pct=momentum_20d,
            vol_20d_pct=vol_20d,
            breadth_pct=breadth_pct,
            sector_ranks=sector_ranks,
            summary=summary,
            claims=ver.claims,
            evidence=[ev],
        )
