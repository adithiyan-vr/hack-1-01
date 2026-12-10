import json
import logging
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import yfinance as yf

from app.cache import app_cache
from app.errors import AppError
from app.market.nifty50 import NIFTY_50_COMPANIES, get_company_meta, normalize_ticker
from app.schemas import (
    DataFreshnessMeta,
    HistoryBar,
    HistoryResponse,
    IndexSeriesPoint,
    MarketIndexSummary,
    MarketIndicesResponse,
    MarketMoversResponse,
    MoverItem,
    QuoteResponse,
)

logger = logging.getLogger(__name__)

SNAPSHOT_PATH = Path(__file__).resolve().parent / "snapshot.json"

QUOTE_TTL_SECONDS = 15.0
QUOTE_STALE_TTL_SECONDS = 1800.0
HISTORY_TTL_SECONDS = 300.0
HISTORY_STALE_TTL_SECONDS = 172800.0

RANGE_TO_YF_PERIOD = {
    "1m": "1mo",
    "1mo": "1mo",
    "3m": "3mo",
    "3mo": "3mo",
    "6m": "6mo",
    "6mo": "6mo",
    "1y": "1y",
    "2y": "2y",
    "5y": "5y",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@lru_cache(maxsize=1)
def load_snapshot() -> Dict[str, Any]:
    """Load compact market fallback snapshot from disk."""
    if not SNAPSHOT_PATH.exists():
        return {}
    with SNAPSHOT_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _extract_series_from_df(df: pd.DataFrame) -> List[IndexSeriesPoint]:
    if df is None or df.empty:
        return []
    close_col = "Close" if "Close" in df.columns else "close"
    if close_col not in df.columns:
        return []
    points: List[IndexSeriesPoint] = []
    for idx, row in df.iterrows():
        val = row[close_col]
        if pd.isna(val):
            continue
        dt_str = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
        points.append(IndexSeriesPoint(date=dt_str, value=round(float(val), 2)))
    return points


def _live_tick_overlay(ticker_obj: yf.Ticker, df_daily: pd.DataFrame) -> Dict[str, Any]:
    """Read freshest intraday price/prev-close/range from 1m bars and fast_info."""
    out: Dict[str, Any] = {}
    closes = df_daily["Close"].dropna() if df_daily is not None and not df_daily.empty and "Close" in df_daily.columns else pd.Series(dtype=float)
    if not closes.empty:
        out["daily_last"] = float(closes.iloc[-1])
        out["daily_prev"] = float(closes.iloc[-2]) if len(closes) >= 2 else float(closes.iloc[-1])

    # Try fast_info first (low-latency real-time snapshot)
    try:
        fi = ticker_obj.fast_info
        lp = getattr(fi, "last_price", None)
        pc = getattr(fi, "previous_close", None) or getattr(fi, "regular_market_previous_close", None)
        dh = getattr(fi, "day_high", None)
        dl = getattr(fi, "day_low", None)
        lv = getattr(fi, "last_volume", None)
        mc = getattr(fi, "market_cap", None)
        if lp and float(lp) > 0:
            out["last_price"] = float(lp)
        if pc and float(pc) > 0:
            out["prev_close"] = float(pc)
        if dh and float(dh) > 0:
            out["day_high"] = float(dh)
        if dl and float(dl) > 0:
            out["day_low"] = float(dl)
        if lv and int(lv) > 0:
            out["volume"] = int(lv)
        if mc and float(mc) > 0:
            out["market_cap"] = float(mc)
    except Exception:
        pass

    # Overlay latest 1m intraday tick if available during/after session
    try:
        df_1m = ticker_obj.history(period="1d", interval="1m")
        if df_1m is not None and not df_1m.empty and "Close" in df_1m.columns:
            c1m = df_1m["Close"].dropna()
            if not c1m.empty:
                out["last_price"] = float(c1m.iloc[-1])
                if "High" in df_1m.columns and not df_1m["High"].dropna().empty:
                    out["day_high"] = float(df_1m["High"].dropna().max())
                if "Low" in df_1m.columns and not df_1m["Low"].dropna().empty:
                    out["day_low"] = float(df_1m["Low"].dropna().min())
                if "Volume" in df_1m.columns and not df_1m["Volume"].dropna().empty:
                    intraday_vol = int(df_1m["Volume"].dropna().sum())
                    if intraday_vol > int(out.get("volume") or 0):
                        out["volume"] = intraday_vol
    except Exception:
        pass

    return out


def _fetch_indices_yfinance() -> Optional[List[MarketIndexSummary]]:
    index_specs = [("^NSEI", "NIFTY 50"), ("^BSESN", "SENSEX")]
    summaries: List[MarketIndexSummary] = []

    for symbol, name in index_specs:
        tk = yf.Ticker(symbol)
        df = tk.history(period="1mo", interval="1d")
        series = _extract_series_from_df(df)
        if not series:
            continue
        tick = _live_tick_overlay(tk, df)
        last_val = round(float(tick.get("last_price") or series[-1].value), 2)
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if series[-1].date == today_str:
            series[-1] = IndexSeriesPoint(date=today_str, value=last_val)
        else:
            # Update latest bar if session is active today
            if tick.get("last_price") is not None and series[-1].value != last_val:
                series.append(IndexSeriesPoint(date=today_str, value=last_val))

        prev_val = float(
            tick.get("prev_close")
            or (series[-2].value if len(series) >= 2 else last_val)
        )
        change = round(last_val - prev_val, 2)
        change_pct = round((change / prev_val * 100.0) if prev_val else 0.0, 2)
        summaries.append(
            MarketIndexSummary(
                symbol=symbol,
                name=name,
                value=last_val,
                change=change,
                change_pct=change_pct,
                series=series,
            )
        )

    return summaries if len(summaries) == 2 else None


def _fetch_indices_nsetools() -> Optional[List[MarketIndexSummary]]:
    try:
        from nsetools import Nse

        nse = Nse()
        nifty_q = nse.get_index_quote("NIFTY 50")
        if not nifty_q:
            return None
        last_val = float(nifty_q.get("last") or nifty_q.get("lastPrice") or 0)
        change = float(nifty_q.get("change") or 0)
        pct = float(nifty_q.get("pChange") or nifty_q.get("percChange") or 0)
        if last_val <= 0:
            return None
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        snap = load_snapshot()
        snap_indices = snap.get("indices", [])
        sensex_snap = next((i for i in snap_indices if i.get("symbol") == "^BSESN"), None)
        out = [
            MarketIndexSummary(
                symbol="^NSEI",
                name="NIFTY 50",
                value=round(last_val, 2),
                change=round(change, 2),
                change_pct=round(pct, 2),
                series=[IndexSeriesPoint(date=today, value=round(last_val, 2))],
            )
        ]
        if sensex_snap:
            out.append(MarketIndexSummary(**sensex_snap))
        return out
    except Exception as exc:
        logger.debug("nsetools indices fallback failed: %s", exc)
        return None


def get_indices(*, refresh: bool = False) -> MarketIndicesResponse:
    """Return NIFTY 50 and SENSEX values + 1M daily series."""
    if refresh:
        app_cache.invalidate("market:indices")
    def _loader() -> Tuple[List[MarketIndexSummary], str, bool, str]:
        yf_res = _fetch_indices_yfinance()
        if yf_res:
            return yf_res, "yfinance", False, _now_iso()

        nse_res = _fetch_indices_nsetools()
        if nse_res:
            return nse_res, "nsetools", False, _now_iso()

        snap = load_snapshot()
        snap_indices = snap.get("indices", [])
        if snap_indices:
            return (
                [MarketIndexSummary(**item) for item in snap_indices],
                "snapshot",
                True,
                snap.get("as_of", _now_iso()),
            )
        raise AppError("UPSTREAM_UNAVAILABLE", "Market index data is temporarily unavailable.", 503)

    val, is_stale, from_cache = app_cache.get_or_set(
        "market:indices",
        ttl_seconds=QUOTE_TTL_SECONDS,
        stale_ttl_seconds=QUOTE_STALE_TTL_SECONDS,
        loader=_loader,
    )
    indices, source, source_stale, as_of = val
    return MarketIndicesResponse(
        indices=indices,
        meta=DataFreshnessMeta(
            source=source,
            as_of=as_of,
            stale=is_stale or source_stale,
            cached=from_cache,
        ),
    )


def _fetch_movers_yfinance() -> Optional[Tuple[List[MoverItem], List[MoverItem]]]:
    tickers = [c["ticker"] for c in NIFTY_50_COMPANIES]
    df = yf.download(
        tickers,
        period="5d",
        interval="1d",
        progress=False,
        group_by="ticker",
        threads=True,
    )
    if df is None or df.empty:
        return None

    items: List[MoverItem] = []
    has_multi = isinstance(df.columns, pd.MultiIndex)

    for comp in NIFTY_50_COMPANIES:
        t = comp["ticker"]
        try:
            sub = df[t] if has_multi and t in df.columns.get_level_values(0) else None
            if sub is None or sub.empty:
                continue
            closes = sub["Close"].dropna()
            if len(closes) < 2:
                continue
            last_price = float(closes.iloc[-1])
            prev_price = float(closes.iloc[-2])
            if prev_price <= 0:
                continue
            change = round(last_price - prev_price, 2)
            change_pct = round((change / prev_price) * 100.0, 2)
            vol_series = sub["Volume"].dropna() if "Volume" in sub.columns else pd.Series(dtype=float)
            volume = int(vol_series.iloc[-1]) if not vol_series.empty else None
            items.append(
                MoverItem(
                    ticker=t,
                    name=comp["name"],
                    sector=comp["sector"],
                    price=round(last_price, 2),
                    change=change,
                    change_pct=change_pct,
                    volume=volume,
                )
            )
        except Exception:
            continue

    if len(items) < 6:
        return None

    sorted_desc = sorted(items, key=lambda x: x.change_pct, reverse=True)
    gainers = sorted_desc[:5]
    losers = sorted(items, key=lambda x: x.change_pct)[:5]
    return gainers, losers


def _fetch_movers_nsetools() -> Optional[Tuple[List[MoverItem], List[MoverItem]]]:
    try:
        from nsetools import Nse

        nse = Nse()
        raw_gainers = nse.get_top_gainers() or []
        raw_losers = nse.get_top_losers() or []

        def _convert(rows: List[dict]) -> List[MoverItem]:
            out: List[MoverItem] = []
            for row in rows[:5]:
                sym = str(row.get("symbol") or "").strip().upper()
                if not sym:
                    continue
                ticker = f"{sym}.NS"
                meta = get_company_meta(ticker)
                price = float(row.get("ltp") or row.get("lastPrice") or 0)
                prev = float(row.get("previousPrice") or row.get("prev_price") or price)
                change = round(price - prev, 2)
                pct = float(row.get("netPrice") or row.get("pChange") or 0)
                out.append(
                    MoverItem(
                        ticker=ticker,
                        name=meta["name"] if meta else sym,
                        sector=meta["sector"] if meta else "NIFTY 50",
                        price=round(price, 2),
                        change=change,
                        change_pct=round(pct, 2),
                        volume=int(row["tradedQuantity"]) if row.get("tradedQuantity") else None,
                    )
                )
            return out

        g = _convert(raw_gainers)
        l = _convert(raw_losers)
        return (g, l) if g and l else None
    except Exception as exc:
        logger.debug("nsetools movers fallback failed: %s", exc)
        return None


def get_movers(*, refresh: bool = False) -> MarketMoversResponse:
    """Return top 5 gainers and top 5 losers across NIFTY 50."""
    if refresh:
        app_cache.invalidate("market:movers")
    def _loader() -> Tuple[List[MoverItem], List[MoverItem], str, bool, str]:
        yf_res = _fetch_movers_yfinance()
        if yf_res:
            return yf_res[0], yf_res[1], "yfinance", False, _now_iso()

        nse_res = _fetch_movers_nsetools()
        if nse_res:
            return nse_res[0], nse_res[1], "nsetools", False, _now_iso()

        snap = load_snapshot()
        movers = snap.get("movers")
        if movers:
            g = [MoverItem(**m) for m in movers.get("gainers", [])]
            l = [MoverItem(**m) for m in movers.get("losers", [])]
            return g, l, "snapshot", True, snap.get("as_of", _now_iso())

        raise AppError("UPSTREAM_UNAVAILABLE", "Market movers are temporarily unavailable.", 503)

    val, is_stale, from_cache = app_cache.get_or_set(
        "market:movers",
        ttl_seconds=QUOTE_TTL_SECONDS,
        stale_ttl_seconds=QUOTE_STALE_TTL_SECONDS,
        loader=_loader,
    )
    gainers, losers, source, source_stale, as_of = val
    return MarketMoversResponse(
        gainers=gainers,
        losers=losers,
        meta=DataFreshnessMeta(
            source=source,
            as_of=as_of,
            stale=is_stale or source_stale,
            cached=from_cache,
        ),
    )


def _fetch_quote_yfinance(ticker: str) -> Optional[QuoteResponse]:
    meta = get_company_meta(ticker)
    t = yf.Ticker(ticker)
    df = t.history(period="5d", interval="1d")
    if df is None or df.empty:
        return None

    closes = df["Close"].dropna()
    if closes.empty:
        return None

    tick = _live_tick_overlay(t, df)
    last_price = float(tick.get("last_price") or closes.iloc[-1])
    prev_price = float(tick.get("prev_close") or (closes.iloc[-2] if len(closes) >= 2 else last_price))
    change = round(last_price - prev_price, 2)
    change_pct = round((change / prev_price * 100.0) if prev_price else 0.0, 2)

    day_high = round(
        float(
            tick.get("day_high")
            or (df["High"].dropna().iloc[-1] if "High" in df.columns and not df["High"].dropna().empty else last_price)
        ),
        2,
    )
    day_low = round(
        float(
            tick.get("day_low")
            or (df["Low"].dropna().iloc[-1] if "Low" in df.columns and not df["Low"].dropna().empty else last_price)
        ),
        2,
    )
    volume = int(
        tick.get("volume")
        or (df["Volume"].dropna().iloc[-1] if "Volume" in df.columns and not df["Volume"].dropna().empty else 0)
    )

    pe_ratio: Optional[float] = None
    market_cap_cr: Optional[float] = None
    name = meta["name"] if meta else ticker
    sector = meta["sector"] if meta else "Equity"

    if tick.get("market_cap"):
        market_cap_cr = round(float(tick["market_cap"]) / 1e7, 2)
    try:
        info = t.info or {}
        if isinstance(info, dict):
            if isinstance(info.get("trailingPE"), (int, float)) and info["trailingPE"] > 0:
                pe_ratio = round(float(info["trailingPE"]), 2)
            if not meta and info.get("shortName"):
                name = str(info["shortName"])
            if not meta and info.get("sector"):
                sector = str(info["sector"])
    except Exception:
        pass

    return QuoteResponse(
        ticker=ticker,
        name=name,
        sector=sector,
        price=round(last_price, 2),
        change=change,
        change_pct=change_pct,
        day_high=day_high,
        day_low=day_low,
        volume=volume,
        pe_ratio=pe_ratio,
        market_cap_cr=market_cap_cr,
        meta=DataFreshnessMeta(source="yfinance", as_of=_now_iso(), stale=False, cached=False),
    )


def _fetch_quote_nsetools(ticker: str) -> Optional[QuoteResponse]:
    try:
        from nsetools import Nse

        sym = ticker.replace(".NS", "").replace(".BO", "")
        nse = Nse()
        q = nse.get_quote(sym)
        if not q:
            return None
        meta = get_company_meta(ticker)
        last_price = float(q.get("lastPrice") or q.get("closePrice") or 0)
        if last_price <= 0:
            return None
        prev_price = float(q.get("previousClose") or last_price)
        change = round(last_price - prev_price, 2)
        change_pct = round(float(q.get("pChange") or ((change / prev_price * 100.0) if prev_price else 0.0)), 2)
        return QuoteResponse(
            ticker=ticker,
            name=meta["name"] if meta else str(q.get("companyName") or ticker),
            sector=meta["sector"] if meta else "Equity",
            price=round(last_price, 2),
            change=change,
            change_pct=change_pct,
            day_high=round(float(q.get("dayHigh") or last_price), 2),
            day_low=round(float(q.get("dayLow") or last_price), 2),
            volume=int(q.get("totalTradedVolume") or 0),
            meta=DataFreshnessMeta(source="nsetools", as_of=_now_iso(), stale=False, cached=False),
        )
    except Exception as exc:
        logger.debug("nsetools quote fallback failed for %s: %s", ticker, exc)
        return None


def get_quote(raw_ticker: str, *, refresh: bool = False) -> QuoteResponse:
    """Fetch quote for a ticker or alias code with yfinance -> nsetools -> snapshot fallback."""
    ticker = normalize_ticker(raw_ticker)
    cache_key = f"market:quote:{ticker}"
    if refresh:
        app_cache.invalidate(cache_key)

    def _loader() -> QuoteResponse:
        yf_q = _fetch_quote_yfinance(ticker)
        if yf_q:
            return yf_q

        nse_q = _fetch_quote_nsetools(ticker)
        if nse_q:
            return nse_q

        snap = load_snapshot()
        snap_quotes = snap.get("quotes", {})
        if ticker in snap_quotes:
            q_data = dict(snap_quotes[ticker])
            q_data["meta"] = DataFreshnessMeta(
                source="snapshot",
                as_of=snap.get("as_of", _now_iso()),
                stale=True,
                cached=False,
            )
            return QuoteResponse(**q_data)

        raise AppError("NOT_FOUND", f"Quote not found for ticker '{raw_ticker}'.", status_code=404)

    val, is_stale, from_cache = app_cache.get_or_set(
        cache_key,
        ttl_seconds=QUOTE_TTL_SECONDS,
        stale_ttl_seconds=QUOTE_STALE_TTL_SECONDS,
        loader=_loader,
    )
    return val.model_copy(
        update={
            "meta": val.meta.model_copy(
                update={"cached": from_cache, "stale": val.meta.stale or is_stale}
            )
        }
    )


def fetch_history_df(raw_ticker: str, period: str = "5y") -> pd.DataFrame:
    """Cached raw OHLCV DataFrame fetcher used by both /market/history and forecast engine."""
    ticker = normalize_ticker(raw_ticker)
    cache_key = f"market:raw_history:{ticker}:{period}"

    def _loader() -> pd.DataFrame:
        df = yf.Ticker(ticker).history(period=period, interval="1d")
        if df is None or df.empty:
            raise AppError("UPSTREAM_UNAVAILABLE", f"No price history returned for {ticker}.", 503)
        return df

    df, _, _ = app_cache.get_or_set(
        cache_key,
        ttl_seconds=HISTORY_TTL_SECONDS,
        stale_ttl_seconds=HISTORY_STALE_TTL_SECONDS,
        loader=_loader,
    )
    return df


def get_history(raw_ticker: str, range_str: str = "1y") -> HistoryResponse:
    """Return daily OHLCV bars for a ticker over range (1m, 3m, 6m, 1y, 5y)."""
    norm_range = range_str.strip().lower()
    if norm_range not in RANGE_TO_YF_PERIOD:
        raise AppError(
            "VALIDATION_ERROR",
            f"Unsupported range '{range_str}'. Use one of: 1m, 3m, 6m, 1y, 5y.",
            status_code=422,
        )
    yf_period = RANGE_TO_YF_PERIOD[norm_range]
    ticker = normalize_ticker(raw_ticker)
    cache_key = f"market:history:{ticker}:{yf_period}"

    def _loader() -> HistoryResponse:
        try:
            df = yf.Ticker(ticker).history(period=yf_period, interval="1d")
        except Exception as exc:
            logger.warning("yfinance history failed for %s: %s", ticker, exc)
            df = pd.DataFrame()

        if df is not None and not df.empty:
            bars: List[HistoryBar] = []
            for idx, row in df.iterrows():
                if pd.isna(row.get("Close")):
                    continue
                dt_str = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
                bars.append(
                    HistoryBar(
                        date=dt_str,
                        open=round(float(row.get("Open", row["Close"])), 2),
                        high=round(float(row.get("High", row["Close"])), 2),
                        low=round(float(row.get("Low", row["Close"])), 2),
                        close=round(float(row["Close"]), 2),
                        volume=int(row.get("Volume", 0) or 0),
                    )
                )
            if bars:
                return HistoryResponse(
                    ticker=ticker,
                    range=norm_range,
                    bars=bars,
                    meta=DataFreshnessMeta(source="yfinance", as_of=_now_iso(), stale=False, cached=False),
                )

        snap = load_snapshot()
        snap_hist = snap.get("history", {}).get(ticker)
        if snap_hist:
            return HistoryResponse(
                ticker=ticker,
                range=norm_range,
                bars=[HistoryBar(**b) for b in snap_hist],
                meta=DataFreshnessMeta(
                    source="snapshot",
                    as_of=snap.get("as_of", _now_iso()),
                    stale=True,
                    cached=False,
                ),
            )

        raise AppError("NOT_FOUND", f"Price history not found for ticker '{raw_ticker}'.", status_code=404)

    val, is_stale, from_cache = app_cache.get_or_set(
        cache_key,
        ttl_seconds=HISTORY_TTL_SECONDS,
        stale_ttl_seconds=HISTORY_STALE_TTL_SECONDS,
        loader=_loader,
    )
    return val.model_copy(
        update={
            "range": norm_range,
            "meta": val.meta.model_copy(
                update={"cached": from_cache, "stale": val.meta.stale or is_stale}
            ),
        }
    )
