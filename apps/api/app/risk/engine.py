import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf
import yaml

from app.cache import app_cache
from app.errors import AppError
from app.market.adapters import fetch_history_df
from app.market.nifty50 import get_company_meta
from app.portfolio.engine import portfolio_engine
from app.schemas import (
    ReplayPoint,
    RiskCorrelationPair,
    RiskReplayResponse,
    RiskStressHoldingImpact,
    RiskStressResponse,
    RiskStressScenarioInput,
    RiskSummaryResponse,
    SectorConcentration,
)

logger = logging.getLogger(__name__)

SENSITIVITIES_PATH = Path(__file__).resolve().parent / "sensitivities.yaml"
DEFAULT_BASKET = ["RELIANCE.NS", "HDFCBANK.NS", "INFY.NS", "ITC.NS", "LT.NS"]


@lru_cache(maxsize=1)
def load_sensitivities() -> Dict[str, Any]:
    if not SENSITIVITIES_PATH.exists():
        return {
            "assumption_note": "Illustrative assumption: sector sensitivities per +25 bps repo hike.",
            "rate_hike_equity_pct_per_25bps": {"Financials": -3.2, "IT": 0.6},
            "rate_hike_forecast_pp_per_25bps": {"Financials": -4.0, "IT": 1.5},
        }
    return yaml.safe_load(SENSITIVITIES_PATH.read_text(encoding="utf-8")) or {}


def compute_max_drawdown_pct(returns: pd.Series) -> float:
    """Deterministic peak-to-trough max drawdown (%) from a daily return series."""
    clean = pd.to_numeric(returns, errors="coerce").dropna()
    if clean.empty:
        return 0.0
    wealth = (1.0 + clean).cumprod()
    peak = wealth.cummax()
    dd = (wealth / peak) - 1.0
    return round(float(dd.min()) * 100.0, 2)


def compute_annualized_vol_pct(returns: pd.Series, trading_days: int = 252) -> float:
    """Deterministic annualized volatility (%) from daily returns."""
    clean = pd.to_numeric(returns, errors="coerce").dropna()
    if len(clean) < 2:
        return 0.0
    return round(float(clean.std(ddof=1) * np.sqrt(trading_days)) * 100.0, 2)


def compute_beta(asset_returns: pd.Series, market_returns: pd.Series) -> float:
    """Deterministic OLS beta = Cov(r_asset, r_mkt) / Var(r_mkt)."""
    aligned = pd.concat([asset_returns.rename("a"), market_returns.rename("m")], axis=1).dropna()
    if len(aligned) < 5:
        return 1.0
    var_m = float(aligned["m"].var(ddof=1))
    if var_m <= 1e-12:
        return 1.0
    cov_am = float(aligned["a"].cov(aligned["m"]))
    return round(cov_am / var_m, 3)


def compute_hhi_and_diversification(weights: List[float]) -> Tuple[float, int]:
    """Herfindahl-Hirschman Index (0..1) and 0..100 diversification score."""
    positive = [float(w) for w in weights if w > 0]
    if not positive:
        return 0.0, 100
    s = sum(positive)
    norm = [w / s for w in positive]
    hhi = sum(w * w for w in norm)
    score = int(round(max(0.0, min(100.0, (1.0 - hhi) * 100.0))))
    return round(hhi, 4), score


def _close_series(df: pd.DataFrame) -> pd.Series:
    if df is None or df.empty:
        return pd.Series(dtype=float)
    col = "Close" if "Close" in df.columns else "close"
    if col not in df.columns:
        return pd.Series(dtype=float)
    s = pd.to_numeric(df[col], errors="coerce").dropna()
    s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
    return s[~s.index.duplicated(keep="last")].sort_index()


def _load_returns_matrix(tickers: List[str], period: str = "1y") -> Tuple[pd.DataFrame, pd.Series]:
    nifty_close = _close_series(fetch_history_df("^NSEI", period=period))
    nifty_ret = nifty_close.pct_change().dropna()

    cols: Dict[str, pd.Series] = {}
    for t in tickers:
        try:
            df = fetch_history_df(t, period=period)
            c = _close_series(df)
            if len(c) >= 10:
                cols[t] = c.pct_change().dropna()
        except Exception as exc:
            logger.debug("Skipping history for %s in risk calc: %s", t, exc)

    if not cols:
        return pd.DataFrame(index=nifty_ret.index), nifty_ret

    mat = pd.DataFrame(cols).sort_index().fillna(0.0)
    return mat, nifty_ret


def _portfolio_holdings_or_reference(user_id: str) -> Tuple[List[dict], float, bool]:
    pf = portfolio_engine.get_portfolio(user_id)
    if pf.holdings:
        items = [
            {
                "ticker": h.ticker,
                "name": h.name,
                "sector": h.sector,
                "market_value": h.market_value,
            }
            for h in pf.holdings
        ]
        return items, pf.total_value, False

    ref_items = []
    for t in DEFAULT_BASKET:
        meta = get_company_meta(t) or {"name": t, "sector": "NIFTY 50"}
        ref_items.append(
            {
                "ticker": t,
                "name": meta["name"],
                "sector": meta["sector"],
                "market_value": pf.total_value / len(DEFAULT_BASKET),
            }
        )
    return ref_items, pf.total_value, True


def get_risk_summary(user_id: str) -> RiskSummaryResponse:
    """Compute deterministic portfolio risk summary (drawdown, vol, beta, HHI, correlations)."""
    items, total_value, is_reference = _portfolio_holdings_or_reference(user_id)
    invested_sum = sum(x["market_value"] for x in items) or 1.0
    tickers = [x["ticker"] for x in items]
    weights_invested = [x["market_value"] / invested_sum for x in items]

    returns_df, nifty_ret = _load_returns_matrix(tickers, period="1y")

    assumptions = [
        "1-year daily closing returns vs ^NSEI (NIFTY 50)",
        "Beta = Cov(portfolio, ^NSEI) / Var(^NSEI); 252 trading days/year volatility",
    ]
    if is_reference:
        assumptions.append(
            "Paper portfolio currently holds 100% cash; metrics computed on a 5-stock equal-weight NIFTY 50 reference basket."
        )

    if not returns_df.empty:
        w_vec = np.array([x["market_value"] / invested_sum for x in items if x["ticker"] in returns_df.columns])
        if w_vec.sum() > 0:
            w_vec = w_vec / w_vec.sum()
            valid_cols = [x["ticker"] for x in items if x["ticker"] in returns_df.columns]
            port_ret = returns_df[valid_cols].dot(w_vec)
            # Scale equity volatility/beta by invested fraction if user actually holds cash + stocks
            invested_ratio = 1.0 if is_reference else min(1.0, invested_sum / max(total_value, 1.0))
            port_ret_total = port_ret * invested_ratio
            max_dd = compute_max_drawdown_pct(port_ret_total)
            ann_vol = compute_annualized_vol_pct(port_ret_total)
            beta = compute_beta(port_ret_total, nifty_ret)
        else:
            max_dd, ann_vol, beta = 0.0, 0.0, 1.0
    else:
        max_dd, ann_vol, beta = 0.0, 0.0, 1.0

    hhi, div_score = compute_hhi_and_diversification(weights_invested)

    sec_map: Dict[str, float] = {}
    denom = invested_sum if is_reference else max(total_value, 1.0)
    for x in items:
        sec_map[x["sector"]] = sec_map.get(x["sector"], 0.0) + x["market_value"]
    sector_concs = [
        SectorConcentration(sector=sec, weight_pct=round((val / denom) * 100.0, 2))
        for sec, val in sorted(sec_map.items(), key=lambda kv: kv[1], reverse=True)
    ]

    top_corrs: List[RiskCorrelationPair] = []
    if returns_df.shape[1] >= 2:
        corr_mat = returns_df.corr()
        pairs: List[Tuple[float, str, float]] = []
        cols = list(corr_mat.columns)
        for i in range(len(cols)):
            for j in range(i + 1, len(cols)):
                cval = float(corr_mat.iloc[i, j])
                if np.isnan(cval):
                    continue
                pairs.append((abs(cval), f"{cols[i]} ↔ {cols[j]}", round(cval, 3)))
        pairs.sort(key=lambda x: x[0], reverse=True)
        top_corrs = [RiskCorrelationPair(pair=label, correlation=val) for _, label, val in pairs[:5]]

    return RiskSummaryResponse(
        max_drawdown_pct=max_dd,
        annualized_vol_pct=ann_vol,
        beta_vs_nifty=beta,
        hhi_concentration=hhi,
        diversification_score=div_score,
        sector_concentrations=sector_concs,
        top_correlations=top_corrs,
        assumptions=assumptions,
    )


def parse_nl_stress_scenario(scenario_text: str) -> RiskStressScenarioInput:
    """Parse natural-language stress prompt into a validated deterministic scenario spec."""
    try:
        from app.agents.stress_parser import parse_stress_scenario  # type: ignore

        parsed = parse_stress_scenario(scenario_text)
        if isinstance(parsed, dict) and parsed.get("type"):
            return RiskStressScenarioInput(
                type=parsed["type"],
                params=parsed.get("params") or {},
            )
    except ImportError:
        pass
    except Exception as exc:
        logger.debug("Optional M3 stress_parser failed, using deterministic fallback: %s", exc)

    text = (scenario_text or "").strip().lower()
    if any(k in text for k in ("2020", "covid", "pandemic", "crash replay")):
        return RiskStressScenarioInput(type="replay", params={"scenario": "covid_2020"})

    if any(k in text for k in ("rate", "repo", "rbi", "bps", "hike")):
        m_bps = re.search(r"(\d+(?:\.\d+)?)\s*bps", text)
        if m_bps:
            bps = float(m_bps.group(1))
        else:
            m_pct = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
            bps = float(m_pct.group(1)) * 100.0 if m_pct else 25.0
        bps = max(5.0, min(bps, 300.0))
        return RiskStressScenarioInput(type="rate_hike", params={"bps": bps})

    sector_keywords = {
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
    }
    m_num = re.search(r"(-?\d+(?:\.\d+)?)\s*%", text)
    mag = abs(float(m_num.group(1))) if m_num else 10.0
    mag = max(1.0, min(mag, 60.0))

    for kw, sec_name in sector_keywords.items():
        if re.search(rf"\b{kw}", text):
            sign = 1.0 if ("rally" in text or "rise" in text or "gain" in text or "+" in text) else -1.0
            return RiskStressScenarioInput(
                type="sector",
                params={"sector": sec_name, "shock_pct": round(sign * mag, 2)},
            )

    return RiskStressScenarioInput(type="market_fall", params={"drop_pct": mag})


def get_covid_2020_replay(user_id: str, scenario: str = "covid_2020") -> RiskReplayResponse:
    """Replay Feb–Mar 2020 COVID drawdown using real NSE daily history from yfinance."""
    if scenario.strip().lower() != "covid_2020":
        raise AppError("NOT_FOUND", f"Replay scenario '{scenario}' not found. Try 'covid_2020'.", 404)

    items, _, is_reference = _portfolio_holdings_or_reference(user_id)
    tickers = [x["ticker"] for x in items]
    invested_sum = sum(x["market_value"] for x in items) or 1.0
    weights_map = {x["ticker"]: x["market_value"] / invested_sum for x in items}

    cache_key = "risk:replay:covid_2020:" + ",".join(sorted(tickers))

    def _loader() -> Dict[str, Any]:
        dl_tickers = list(dict.fromkeys(tickers + ["^NSEI"]))
        raw = yf.download(
            dl_tickers,
            start="2020-02-01",
            end="2020-04-15",
            interval="1d",
            progress=False,
            group_by="ticker",
            threads=True,
        )
        if raw is None or raw.empty:
            raise AppError("UPSTREAM_UNAVAILABLE", "Unable to fetch Feb–Mar 2020 historical replay data.", 503)

        has_multi = isinstance(raw.columns, pd.MultiIndex)
        if has_multi and "^NSEI" in raw.columns.get_level_values(0):
            nifty_c = _close_series(raw["^NSEI"])
        else:
            nifty_c = _close_series(yf.Ticker("^NSEI").history(start="2020-02-01", end="2020-04-15"))

        if nifty_c.empty:
            raise AppError("UPSTREAM_UNAVAILABLE", "NIFTY 50 Feb–Mar 2020 series unavailable.", 503)

        nifty_ret = nifty_c.pct_change().fillna(0.0)
        stock_rets: Dict[str, pd.Series] = {}
        for t in tickers:
            if has_multi and t in raw.columns.get_level_values(0):
                sc = _close_series(raw[t])
                if len(sc) >= 15:
                    stock_rets[t] = sc.pct_change().reindex(nifty_ret.index).fillna(0.0)

        if stock_rets:
            valid_w = {t: weights_map[t] for t in stock_rets}
            w_sum = sum(valid_w.values()) or 1.0
            port_ret = sum(stock_rets[t] * (valid_w[t] / w_sum) for t in stock_rets)
        else:
            port_ret = nifty_ret.copy()

        port_idx = 100.0 * (1.0 + port_ret).cumprod()
        nifty_idx = 100.0 * (1.0 + nifty_ret).cumprod()
        # Normalize day 0 to 100.0
        port_idx = port_idx / float(port_idx.iloc[0]) * 100.0
        nifty_idx = nifty_idx / float(nifty_idx.iloc[0]) * 100.0

        series = [
            ReplayPoint(
                date=dt.strftime("%Y-%m-%d"),
                portfolio_indexed=round(float(port_idx.loc[dt]), 2),
                nifty_indexed=round(float(nifty_idx.loc[dt]), 2),
            )
            for dt in nifty_idx.index
        ]

        port_dd = compute_max_drawdown_pct(port_ret)
        nifty_dd = compute_max_drawdown_pct(nifty_ret)
        worst_day = round(float(port_ret.min()) * 100.0, 2)
        return {
            "series": [s.model_dump() for s in series],
            "port_dd": port_dd,
            "nifty_dd": nifty_dd,
            "worst_day": worst_day,
            "missing_tickers": [t for t in tickers if t not in stock_rets],
        }

    data, _, _ = app_cache.get_or_set(cache_key, ttl_seconds=86400.0, loader=_loader)
    assumptions = [
        "Actual daily NSE closes from 2020-02-01 to 2020-04-15 via yfinance, indexed to 100 at start",
        "Static current portfolio weights held without intraday rebalancing",
    ]
    if is_reference:
        assumptions.append("Portfolio has 0 holdings; replayed 5-stock equal-weight NIFTY 50 reference basket.")
    if data["missing_tickers"]:
        assumptions.append(
            f"Excluded post-2020 listings unavailable in Feb 2020: {', '.join(data['missing_tickers'])}."
        )

    return RiskReplayResponse(
        scenario="covid_2020",
        title="Feb–Mar 2020 COVID-19 Crash Replay",
        period="Feb 2020 – Apr 2020",
        portfolio_drawdown_pct=data["port_dd"],
        nifty_drawdown_pct=data["nifty_dd"],
        worst_day_pct=data["worst_day"],
        series=[ReplayPoint(**p) for p in data["series"]],
        assumptions=assumptions,
        summary=(
            f"Over Feb–Apr 2020, this allocation experienced a {data['port_dd']:.2f}% max drawdown "
            f"(worst single day {data['worst_day']:.2f}%) versus {data['nifty_dd']:.2f}% for NIFTY 50."
        ),
    )


def run_stress_test(
    user_id: str,
    *,
    scenario_text: Optional[str] = None,
    scenario: Optional[RiskStressScenarioInput] = None,
) -> RiskStressResponse:
    """Run deterministic portfolio stress test (market_fall, rate_hike, sector, or replay)."""
    spec = scenario or (parse_nl_stress_scenario(scenario_text) if scenario_text else None)
    if spec is None:
        raise AppError("VALIDATION_ERROR", "Provide either scenario_text or scenario object.", status_code=422)

    if spec.type == "replay":
        rep = get_covid_2020_replay(user_id, str(spec.params.get("scenario", "covid_2020")))
        items, total_value, _ = _portfolio_holdings_or_reference(user_id)
        impact_inr = round(total_value * (rep.portfolio_drawdown_pct / 100.0), 2)
        holdings_impact = [
            RiskStressHoldingImpact(
                ticker=x["ticker"],
                sector=x["sector"],
                current_value=round(x["market_value"], 2),
                estimated_change_pct=rep.portfolio_drawdown_pct,
                estimated_pnl=round(x["market_value"] * rep.portfolio_drawdown_pct / 100.0, 2),
            )
            for x in items
        ]
        return RiskStressResponse(
            scenario_label=rep.title,
            scenario_type="replay",
            portfolio_impact_pct=rep.portfolio_drawdown_pct,
            portfolio_impact_inr=impact_inr,
            projected_value_inr=round(total_value + impact_inr, 2),
            holdings_impact=holdings_impact,
            assumptions=rep.assumptions,
            explanation=rep.summary,
        )

    items, total_value, is_reference = _portfolio_holdings_or_reference(user_id)
    sens = load_sensitivities()
    assumptions: List[str] = []
    holdings_impact: List[RiskStressHoldingImpact] = []

    if spec.type == "market_fall":
        drop_pct = abs(float(spec.params.get("drop_pct", 10.0)))
        scenario_label = f"Market fall -{drop_pct:g}% (beta-adjusted)"
        returns_df, nifty_ret = _load_returns_matrix([x["ticker"] for x in items], period="1y")
        assumptions.extend(
            [
                f"Beta-adjusted shock: holding impact = -{drop_pct:g}% × 1y OLS beta vs ^NSEI",
                "Cash balance assumed unaffected (0% change)",
            ]
        )
        for x in items:
            t = x["ticker"]
            beta_i = compute_beta(returns_df[t], nifty_ret) if t in returns_df.columns else 1.0
            chg_pct = round(-drop_pct * beta_i, 2)
            pnl = round(x["market_value"] * (chg_pct / 100.0), 2)
            holdings_impact.append(
                RiskStressHoldingImpact(
                    ticker=t,
                    sector=x["sector"],
                    current_value=round(x["market_value"], 2),
                    estimated_change_pct=chg_pct,
                    estimated_pnl=pnl,
                )
            )

    elif spec.type == "rate_hike":
        bps = float(spec.params.get("bps", 25.0))
        scale = bps / 25.0
        scenario_label = f"RBI repo rate +{bps:g} bps shock"
        sec_sens = sens.get("rate_hike_equity_pct_per_25bps", {})
        assumptions.extend(
            [
                str(sens.get("assumption_note", "Illustrative assumption: sector rate sensitivities.")),
                f"Scaled linearly by {scale:.2f}x for +{bps:g} bps vs +25 bps baseline; cash unaffected",
            ]
        )
        for x in items:
            base_chg = float(sec_sens.get(x["sector"], -1.0))
            chg_pct = round(base_chg * scale, 2)
            pnl = round(x["market_value"] * (chg_pct / 100.0), 2)
            holdings_impact.append(
                RiskStressHoldingImpact(
                    ticker=x["ticker"],
                    sector=x["sector"],
                    current_value=round(x["market_value"], 2),
                    estimated_change_pct=chg_pct,
                    estimated_pnl=pnl,
                )
            )

    elif spec.type == "sector":
        target_sector = str(spec.params.get("sector", "IT")).strip()
        shock_pct = float(spec.params.get("shock_pct", -10.0))
        scenario_label = f"{target_sector} sector shock ({shock_pct:+.1f}%)"
        assumptions.extend(
            [
                f"Direct shock of {shock_pct:+.1f}% applied only to {target_sector} holdings; other sectors & cash 0%",
            ]
        )
        for x in items:
            chg_pct = round(shock_pct, 2) if x["sector"].lower() == target_sector.lower() else 0.0
            pnl = round(x["market_value"] * (chg_pct / 100.0), 2)
            holdings_impact.append(
                RiskStressHoldingImpact(
                    ticker=x["ticker"],
                    sector=x["sector"],
                    current_value=round(x["market_value"], 2),
                    estimated_change_pct=chg_pct,
                    estimated_pnl=pnl,
                )
            )
    else:
        raise AppError("VALIDATION_ERROR", f"Unsupported stress scenario '{spec.type}'.", status_code=422)

    if is_reference:
        assumptions.append("Portfolio currently holds 0 stocks; stress test simulated on 5-stock NIFTY 50 reference basket.")

    total_impact_inr = round(sum(h.estimated_pnl for h in holdings_impact), 2)
    denom = max(total_value, 1.0)
    total_impact_pct = round((total_impact_inr / denom) * 100.0, 2)
    projected_val = round(total_value + total_impact_inr, 2)

    explanation = (
        f"Under {scenario_label}, estimated portfolio value moves by {total_impact_pct:+.2f}% "
        f"(₹{total_impact_inr:+,.2f}), from ₹{total_value:,.2f} to ₹{projected_val:,.2f}. "
        f"Educational simulation only, not investment advice."
    )

    return RiskStressResponse(
        scenario_label=scenario_label,
        scenario_type=spec.type,
        portfolio_impact_pct=total_impact_pct,
        portfolio_impact_inr=total_impact_inr,
        projected_value_inr=projected_val,
        holdings_impact=holdings_impact,
        assumptions=assumptions,
        explanation=explanation,
    )


def portfolio_risk_diff(
    user_id: str,
    *,
    rate_hike_bps: Optional[float] = None,
    sector_shocks_pct: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """
    M2-14 shock hook callable by M3 shock router.

    Computes deterministic before/after portfolio risk & valuation diff for a verified macro shock.
    """
    before_summary = get_risk_summary(user_id)
    pf = portfolio_engine.get_portfolio(user_id)

    if rate_hike_bps is not None:
        stress = run_stress_test(
            user_id,
            scenario=RiskStressScenarioInput(type="rate_hike", params={"bps": float(rate_hike_bps)}),
        )
    elif sector_shocks_pct:
        items, total_value, _ = _portfolio_holdings_or_reference(user_id)
        norm_map = {k.strip().lower(): float(v) for k, v in sector_shocks_pct.items()}
        impacts: List[RiskStressHoldingImpact] = []
        for x in items:
            chg = round(norm_map.get(x["sector"].lower(), 0.0), 2)
            pnl = round(x["market_value"] * (chg / 100.0), 2)
            impacts.append(
                RiskStressHoldingImpact(
                    ticker=x["ticker"],
                    sector=x["sector"],
                    current_value=round(x["market_value"], 2),
                    estimated_change_pct=chg,
                    estimated_pnl=pnl,
                )
            )
        impact_inr = round(sum(i.estimated_pnl for i in impacts), 2)
        impact_pct = round((impact_inr / max(total_value, 1.0)) * 100.0, 2)
        stress = RiskStressResponse(
            scenario_label="Verified macro sector shock",
            scenario_type="sector",
            portfolio_impact_pct=impact_pct,
            portfolio_impact_inr=impact_inr,
            projected_value_inr=round(total_value + impact_inr, 2),
            holdings_impact=impacts,
            assumptions=["Deterministic sector sensitivity impact; cash unaffected."],
            explanation=f"Estimated portfolio impact {impact_pct:+.2f}% (₹{impact_inr:+,.2f}).",
        )
    else:
        stress = run_stress_test(
            user_id,
            scenario=RiskStressScenarioInput(type="rate_hike", params={"bps": 25.0}),
        )

    before_dict = {
        "portfolio_value_inr": round(pf.total_value, 2),
        "beta_vs_nifty": before_summary.beta_vs_nifty,
        "annualized_vol_pct": before_summary.annualized_vol_pct,
        "max_drawdown_pct": before_summary.max_drawdown_pct,
    }
    after_dict = {
        "portfolio_value_inr": stress.projected_value_inr,
        "portfolio_impact_pct": stress.portfolio_impact_pct,
        "portfolio_impact_inr": stress.portfolio_impact_inr,
        "beta_vs_nifty": before_summary.beta_vs_nifty,
    }

    changes = [
        {
            "item": "Portfolio Value",
            "from": f"₹{pf.total_value:,.2f}",
            "to": f"₹{stress.projected_value_inr:,.2f}",
            "why": f"{stress.scenario_label} ({stress.portfolio_impact_pct:+.2f}%)",
        }
    ]
    for hi in sorted(stress.holdings_impact, key=lambda h: abs(h.estimated_pnl), reverse=True)[:4]:
        if hi.estimated_change_pct == 0:
            continue
        changes.append(
            {
                "item": f"{hi.ticker} ({hi.sector})",
                "from": f"₹{hi.current_value:,.2f}",
                "to": f"₹{hi.current_value + hi.estimated_pnl:,.2f}",
                "why": f"Sector sensitivity {hi.estimated_change_pct:+.2f}%",
            }
        )

    return {
        "before": before_dict,
        "after": after_dict,
        "changes": changes,
        "assumptions": stress.assumptions,
        "explanation": stress.explanation,
    }
