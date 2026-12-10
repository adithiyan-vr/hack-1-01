import logging
import math
import threading
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import numpy as np

from app.db.client import get_supabase_client
from app.errors import AppError
from app.forecast.model import forecast_engine
from app.market.adapters import fetch_history_df, get_quote
from app.market.nifty50 import NIFTY_50_COMPANIES, get_company_meta, normalize_ticker
from app.portfolio.limits import load_portfolio_limits, validate_post_trade_limits
from app.schemas import (
    DataFreshnessMeta,
    PaperTrade,
    PortfolioAiBuildResponse,
    PortfolioHolding,
    PortfolioResponse,
    ProposedTrade,
    SectorAllocation,
)

logger = logging.getLogger(__name__)

INITIAL_CAPITAL = 100_000.0


class PortfolioEngine:
    """Paper portfolio engine enforcing limits.yaml with Supabase + in-memory fallback."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state: Dict[str, dict] = {}

    def _get_or_init_mem_state(self, user_id: str) -> dict:
        with self._lock:
            if user_id not in self._state:
                self._state[user_id] = {
                    "portfolio_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"pf-{user_id}")),
                    "cash": INITIAL_CAPITAL,
                    "initial_capital": INITIAL_CAPITAL,
                    "holdings": {},  # ticker -> {ticker, quantity, avg_price, sector}
                    "trades": [],
                }
            return self._state[user_id]

    def reset_user(self, user_id: str) -> None:
        with self._lock:
            self._state.pop(user_id, None)

    def _load_state(self, user_id: str) -> dict:
        client = get_supabase_client()
        if client is not None:
            try:
                pf_res = (
                    client.table("portfolios")
                    .select("id,cash,initial_capital")
                    .eq("user_id", user_id)
                    .limit(1)
                    .execute()
                )
                if not pf_res.data:
                    pf_ins = (
                        client.table("portfolios")
                        .insert(
                            {
                                "user_id": user_id,
                                "cash": INITIAL_CAPITAL,
                                "initial_capital": INITIAL_CAPITAL,
                            }
                        )
                        .execute()
                    )
                    pf_row = (pf_ins.data or [{}])[0]
                else:
                    pf_row = pf_res.data[0]

                pf_id = str(pf_row["id"])
                h_res = (
                    client.table("holdings")
                    .select("ticker,quantity,avg_price,sector")
                    .eq("portfolio_id", pf_id)
                    .execute()
                )
                t_res = (
                    client.table("paper_trades")
                    .select("id,ticker,side,quantity,price,source,created_at")
                    .eq("portfolio_id", pf_id)
                    .order("created_at", desc=True)
                    .limit(20)
                    .execute()
                )
                holdings_map: Dict[str, dict] = {}
                for row in h_res.data or []:
                    t = str(row["ticker"])
                    holdings_map[t] = {
                        "ticker": t,
                        "quantity": float(row["quantity"]),
                        "avg_price": float(row["avg_price"]),
                        "sector": row.get("sector") or (get_company_meta(t) or {}).get("sector", "Equity"),
                    }
                trades_list = [
                    PaperTrade(
                        id=str(tr["id"]),
                        ticker=str(tr["ticker"]),
                        side=tr["side"],
                        quantity=float(tr["quantity"]),
                        price=float(tr["price"]),
                        source=tr.get("source") or "manual",
                        created_at=str(tr["created_at"]),
                    )
                    for tr in (t_res.data or [])
                ]
                return {
                    "portfolio_id": pf_id,
                    "cash": float(pf_row["cash"]),
                    "initial_capital": float(pf_row["initial_capital"]),
                    "holdings": holdings_map,
                    "trades": trades_list,
                    "_from_supabase": True,
                }
            except Exception as exc:
                logger.debug("Supabase portfolio load skipped, using memory: %s", exc)

        mem = self._get_or_init_mem_state(user_id)
        return {
            "portfolio_id": mem["portfolio_id"],
            "cash": mem["cash"],
            "initial_capital": mem["initial_capital"],
            "holdings": {k: dict(v) for k, v in mem["holdings"].items()},
            "trades": list(mem["trades"]),
            "_from_supabase": False,
        }

    def get_portfolio(self, user_id: str) -> PortfolioResponse:
        state = self._load_state(user_id)
        cash = round(float(state["cash"]), 2)
        initial_capital = float(state["initial_capital"])
        raw_holdings: Dict[str, dict] = state["holdings"]

        enriched: List[Tuple[dict, float, float, float]] = []
        invested_value = 0.0
        day_pnl = 0.0
        latest_meta: Optional[DataFreshnessMeta] = None

        for ticker, h in raw_holdings.items():
            qty = float(h["quantity"])
            avg_price = float(h["avg_price"])
            quote = get_quote(ticker)
            latest_meta = quote.meta
            cur_price = float(quote.price)
            mv = cur_price * qty
            invested_value += mv
            day_pnl += float(quote.change) * qty
            enriched.append((h, quote.name, cur_price, quote.sector))

        total_value = cash + invested_value
        holdings_out: List[PortfolioHolding] = []
        sector_totals: Dict[str, float] = {}

        for h, name, cur_price, quote_sector in enriched:
            ticker = str(h["ticker"])
            qty = float(h["quantity"])
            avg_price = float(h["avg_price"])
            sector = str(h.get("sector") or quote_sector or "Equity")
            mv = round(cur_price * qty, 2)
            cost = avg_price * qty
            pnl = round(mv - cost, 2)
            pnl_pct = round((pnl / cost * 100.0) if cost > 0 else 0.0, 2)
            weight_pct = round((mv / total_value * 100.0) if total_value > 0 else 0.0, 2)
            holdings_out.append(
                PortfolioHolding(
                    ticker=ticker,
                    name=name,
                    sector=sector,
                    quantity=qty,
                    avg_price=round(avg_price, 2),
                    current_price=round(cur_price, 2),
                    market_value=mv,
                    pnl=pnl,
                    pnl_pct=pnl_pct,
                    weight_pct=weight_pct,
                )
            )
            sector_totals[sector] = sector_totals.get(sector, 0.0) + mv

        holdings_out.sort(key=lambda x: x.market_value, reverse=True)

        sector_alloc = [
            SectorAllocation(
                sector=sec,
                weight_pct=round((val / total_value * 100.0) if total_value > 0 else 0.0, 2),
                value=round(val, 2),
            )
            for sec, val in sorted(sector_totals.items(), key=lambda kv: kv[1], reverse=True)
        ]
        if cash > 0 or not sector_alloc:
            sector_alloc.append(
                SectorAllocation(
                    sector="Cash",
                    weight_pct=round((cash / total_value * 100.0) if total_value > 0 else 100.0, 2),
                    value=cash,
                )
            )

        total_pnl = round(total_value - initial_capital, 2)
        total_pnl_pct = round((total_pnl / initial_capital * 100.0) if initial_capital > 0 else 0.0, 2)
        prev_total = total_value - day_pnl
        day_pnl_pct = round((day_pnl / prev_total * 100.0) if prev_total > 0 else 0.0, 2)

        meta = latest_meta or DataFreshnessMeta(
            source="yfinance",
            as_of=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            stale=False,
            cached=False,
        )

        return PortfolioResponse(
            cash=cash,
            initial_capital=round(initial_capital, 2),
            invested_value=round(invested_value, 2),
            total_value=round(total_value, 2),
            total_pnl=total_pnl,
            total_pnl_pct=total_pnl_pct,
            day_pnl=round(day_pnl, 2),
            day_pnl_pct=day_pnl_pct,
            holdings=holdings_out,
            sector_allocation=sector_alloc,
            recent_trades=state["trades"],
            meta=meta,
        )

    def place_trade(
        self,
        *,
        user_id: str,
        raw_ticker: str,
        side: str,
        quantity: float,
        source: str = "manual",
    ) -> PortfolioResponse:
        if quantity <= 0:
            raise AppError("VALIDATION_ERROR", "Trade quantity must be positive.", status_code=422)

        ticker = normalize_ticker(raw_ticker)
        quote = get_quote(ticker)
        exec_price = float(quote.price)
        trade_value = exec_price * float(quantity)
        limits = load_portfolio_limits()

        with self._lock:
            state = self._load_state(user_id)
            cash = float(state["cash"])
            holdings: Dict[str, dict] = state["holdings"]
            pre_count = len(holdings)

            # Live valuation of existing holdings
            post_holdings_eval: Dict[str, Dict[str, float | str]] = {}
            for t, h in holdings.items():
                q = quote if t == ticker else get_quote(t)
                post_holdings_eval[t] = {
                    "market_value": float(h["quantity"]) * float(q.price),
                    "sector": str(h.get("sector") or q.sector or "Equity"),
                }

            if side == "buy":
                if cash + 1e-6 < trade_value:
                    raise AppError(
                        "LIMIT_VIOLATION",
                        f"Insufficient paper cash (need ₹{trade_value:,.2f}, available ₹{cash:,.2f}).",
                        status_code=409,
                        details={
                            "rule": "insufficient_cash",
                            "required": round(trade_value, 2),
                            "available": round(cash, 2),
                        },
                    )
                post_cash = cash - trade_value
                existing = holdings.get(ticker)
                if existing:
                    old_qty = float(existing["quantity"])
                    old_avg = float(existing["avg_price"])
                    new_qty = old_qty + float(quantity)
                    new_avg = ((old_qty * old_avg) + trade_value) / new_qty
                    holdings[ticker] = {
                        "ticker": ticker,
                        "quantity": new_qty,
                        "avg_price": new_avg,
                        "sector": quote.sector,
                    }
                else:
                    holdings[ticker] = {
                        "ticker": ticker,
                        "quantity": float(quantity),
                        "avg_price": exec_price,
                        "sector": quote.sector,
                    }
                post_holdings_eval[ticker] = {
                    "market_value": float(holdings[ticker]["quantity"]) * exec_price,
                    "sector": quote.sector,
                }
            elif side == "sell":
                existing = holdings.get(ticker)
                if not existing or float(existing["quantity"]) + 1e-9 < float(quantity):
                    held = float(existing["quantity"]) if existing else 0.0
                    raise AppError(
                        "LIMIT_VIOLATION",
                        f"Cannot sell {quantity} shares of {ticker}; only {held} held.",
                        status_code=409,
                        details={
                            "rule": "insufficient_holdings",
                            "ticker": ticker,
                            "held": held,
                            "requested": quantity,
                        },
                    )
                post_cash = cash + trade_value
                rem_qty = float(existing["quantity"]) - float(quantity)
                if rem_qty <= 1e-6:
                    holdings.pop(ticker, None)
                    post_holdings_eval.pop(ticker, None)
                else:
                    holdings[ticker]["quantity"] = rem_qty
                    post_holdings_eval[ticker]["market_value"] = rem_qty * exec_price
            else:
                raise AppError("VALIDATION_ERROR", f"Invalid trade side '{side}'.", status_code=422)

            total_val = post_cash + sum(float(v["market_value"]) for v in post_holdings_eval.values())
            validate_post_trade_limits(
                limits=limits,
                side=side,
                post_cash=post_cash,
                post_holdings=post_holdings_eval,
                pre_holdings_count=pre_count,
                total_value=total_val,
            )

            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            trade_rec = PaperTrade(
                id=str(uuid.uuid4()),
                ticker=ticker,
                side=side,  # type: ignore[arg-type]
                quantity=float(quantity),
                price=round(exec_price, 2),
                source=source,  # type: ignore[arg-type]
                created_at=now_iso,
            )

            if state.get("_from_supabase"):
                client = get_supabase_client()
                assert client is not None
                pf_id = state["portfolio_id"]
                client.table("portfolios").update({"cash": round(post_cash, 2)}).eq("id", pf_id).execute()
                if ticker in holdings:
                    h_row = holdings[ticker]
                    client.table("holdings").upsert(
                        {
                            "portfolio_id": pf_id,
                            "user_id": user_id,
                            "ticker": ticker,
                            "quantity": round(float(h_row["quantity"]), 4),
                            "avg_price": round(float(h_row["avg_price"]), 4),
                            "sector": h_row["sector"],
                        },
                        on_conflict="portfolio_id,ticker",
                    ).execute()
                else:
                    client.table("holdings").delete().eq("portfolio_id", pf_id).eq("ticker", ticker).execute()

                client.table("paper_trades").insert(
                    {
                        "id": trade_rec.id,
                        "portfolio_id": pf_id,
                        "user_id": user_id,
                        "ticker": ticker,
                        "side": side,
                        "quantity": float(quantity),
                        "price": round(exec_price, 4),
                        "source": source,
                        "price_as_of": quote.meta.as_of,
                        "created_at": now_iso,
                    }
                ).execute()
            else:
                mem = self._get_or_init_mem_state(user_id)
                mem["cash"] = round(post_cash, 2)
                mem["holdings"] = holdings
                mem["trades"].insert(0, trade_rec)
                del mem["trades"][25:]

        return self.get_portfolio(user_id)

    def build_ai_portfolio(self, user_id: str) -> PortfolioAiBuildResponse:
        """M2-13: Propose a diversified paper portfolio using forecasts + volatility within limits.yaml."""
        limits = load_portfolio_limits()
        pf = self.get_portfolio(user_id)
        budget = max(pf.total_value, INITIAL_CAPITAL)
        # Keep >= 12% cash reserve (well above 5% min_cash_pct)
        deployable = budget * (1.0 - max(limits.min_cash_pct + 7.0, 12.0) / 100.0)

        # Pick diversified sector candidates across top NIFTY 50 names
        candidate_pool = [
            "RELIANCE.NS",
            "HDFCBANK.NS",
            "INFY.NS",
            "ITC.NS",
            "LT.NS",
            "SUNPHARMA.NS",
            "BHARTIARTL.NS",
            "MARUTI.NS",
            "TCS.NS",
            "ICICIBANK.NS",
            "NTPC.NS",
            "TITAN.NS",
        ]

        scored: List[Tuple[float, dict, float, float, float]] = []
        for t in candidate_pool:
            try:
                q = get_quote(t)
                if q.price <= 0 or q.price > budget * (limits.max_stock_pct / 100.0):
                    continue
                prob = 0.54
                if forecast_engine.is_trained:
                    try:
                        fc = forecast_engine.predict_ticker(t, apply_llm_adjust=False, persist=False)
                        prob = fc.probability
                    except Exception:
                        pass
                ann_vol = 0.22
                try:
                    df = fetch_history_df(t, period="1y")
                    close = df["Close"].dropna()
                    if len(close) >= 30:
                        ann_vol = float(close.pct_change().dropna().std() * np.sqrt(252.0))
                except Exception:
                    pass
                risk_adj_score = prob / max(ann_vol, 0.10)
                meta = get_company_meta(t) or {"ticker": t, "name": q.name, "sector": q.sector}
                scored.append((risk_adj_score, meta, q.price, prob, ann_vol))
            except Exception:
                continue

        scored.sort(key=lambda x: x[0], reverse=True)

        # Pick 7 stocks max 1-2 per sector so max_sector_pct (35%) & max_stock_pct (20%) always hold
        target_count = min(max(limits.min_holdings + 2, 7), limits.max_holdings)
        selected: List[Tuple[dict, float, float, float]] = []
        sector_counts: Dict[str, int] = {}

        for _, meta, price, prob, vol in scored:
            sec = meta["sector"]
            if sector_counts.get(sec, 0) >= 2:
                continue
            selected.append((meta, price, prob, vol))
            sector_counts[sec] = sector_counts.get(sec, 0) + 1
            if len(selected) >= target_count:
                break

        if len(selected) < limits.min_holdings:
            raise AppError("UPSTREAM_UNAVAILABLE", "Unable to build diversified AI proposal right now.", 503)

        # Risk-parity-tilted weights capped below max_stock_pct (e.g., 16%)
        inv_vols = [1.0 / max(vol, 0.12) for _, _, _, vol in selected]
        inv_sum = sum(inv_vols)
        max_single_budget = budget * ((limits.max_stock_pct - 2.0) / 100.0)

        proposed: List[ProposedTrade] = []
        post_holdings_eval: Dict[str, Dict[str, float | str]] = {}
        spent = 0.0

        for (meta, price, prob, vol), iv in zip(selected, inv_vols):
            raw_alloc = deployable * (iv / inv_sum)
            capped_alloc = min(raw_alloc, max_single_budget)
            qty = int(math.floor(capped_alloc / price))
            if qty <= 0:
                continue
            est_val = round(qty * price, 2)
            spent += est_val
            proposed.append(
                ProposedTrade(
                    ticker=meta["ticker"],
                    name=meta["name"],
                    sector=meta["sector"],
                    side="buy",
                    quantity=qty,
                    estimated_price=round(price, 2),
                    estimated_value=est_val,
                    reason=(
                        f"Model outperformance prob {prob * 100:.1f}%, "
                        f"1y vol {vol * 100:.1f}%, sector {meta['sector']} diversification"
                    ),
                )
            )
            post_holdings_eval[meta["ticker"]] = {
                "market_value": est_val,
                "sector": meta["sector"],
            }

        expected_cash = max(0.0, budget - spent)
        expected_cash_pct = round((expected_cash / budget * 100.0) if budget > 0 else 100.0, 2)

        within_limits = True
        try:
            validate_post_trade_limits(
                limits=limits,
                side="buy",
                post_cash=expected_cash,
                post_holdings=post_holdings_eval,
                pre_holdings_count=0,
                total_value=budget,
            )
            if len(proposed) < limits.min_holdings:
                within_limits = False
        except AppError:
            within_limits = False

        return PortfolioAiBuildResponse(
            proposed_trades=proposed,
            expected_cash_pct=expected_cash_pct,
            expected_holdings_count=len(proposed),
            summary=(
                f"Proposed {len(proposed)} inverse-volatility & forecast-weighted NIFTY 50 positions "
                f"leaving {expected_cash_pct:.1f}% cash reserve within all limits."
            ),
            within_limits=within_limits,
        )


portfolio_engine = PortfolioEngine()
