"""Build a compact (<100 KB) offline fallback snapshot from live yfinance data."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

API_DIR = Path(__file__).resolve().parents[2]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

import pandas as pd
import yfinance as yf

from app.market.adapters import _fetch_indices_yfinance, _fetch_movers_yfinance
from app.market.news_client import _fetch_yfinance_news
from app.market.nifty50 import NIFTY_50_COMPANIES

OUT_PATH = Path(__file__).resolve().parent / "snapshot.json"


def build_snapshot() -> None:
    as_of = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    indices = _fetch_indices_yfinance() or []
    movers = _fetch_movers_yfinance()
    news = _fetch_yfinance_news(6)

    tickers = [c["ticker"] for c in NIFTY_50_COMPANIES]
    df = yf.download(tickers, period="5d", interval="1d", progress=False, group_by="ticker", threads=True)
    has_multi = isinstance(df.columns, pd.MultiIndex)
    quotes = {}

    for comp in NIFTY_50_COMPANIES:
        t = comp["ticker"]
        try:
            sub = df[t] if has_multi and t in df.columns.get_level_values(0) else None
            if sub is None or sub.empty:
                continue
            closes = sub["Close"].dropna()
            if closes.empty:
                continue
            last_p = float(closes.iloc[-1])
            prev_p = float(closes.iloc[-2]) if len(closes) >= 2 else last_p
            chg = round(last_p - prev_p, 2)
            chg_pct = round((chg / prev_p * 100.0) if prev_p else 0.0, 2)
            hi = round(float(sub["High"].dropna().iloc[-1]), 2)
            lo = round(float(sub["Low"].dropna().iloc[-1]), 2)
            vol = int(sub["Volume"].dropna().iloc[-1]) if "Volume" in sub.columns and not sub["Volume"].dropna().empty else 0
            quotes[t] = {
                "ticker": t,
                "name": comp["name"],
                "sector": comp["sector"],
                "price": round(last_p, 2),
                "change": chg,
                "change_pct": chg_pct,
                "day_high": hi,
                "day_low": lo,
                "volume": vol,
            }
        except Exception:
            continue

    # Compact 1M history for top 5 demo tickers + ^NSEI
    history = {}
    for sym in ["^NSEI", "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS"]:
        try:
            hdf = yf.Ticker(sym).history(period="1mo", interval="1d")
            bars = []
            for idx, row in hdf.iterrows():
                if pd.isna(row.get("Close")):
                    continue
                bars.append(
                    {
                        "date": idx.strftime("%Y-%m-%d"),
                        "open": round(float(row["Open"]), 2),
                        "high": round(float(row["High"]), 2),
                        "low": round(float(row["Low"]), 2),
                        "close": round(float(row["Close"]), 2),
                        "volume": int(row.get("Volume", 0) or 0),
                    }
                )
            if bars:
                history[sym] = bars
        except Exception:
            continue

    payload = {
        "as_of": as_of,
        "indices": [i.model_dump() for i in indices],
        "movers": {
            "gainers": [m.model_dump() for m in (movers[0] if movers else [])],
            "losers": [m.model_dump() for m in (movers[1] if movers else [])],
        },
        "quotes": quotes,
        "news": [n.model_dump() for n in news],
        "history": history,
    }

    OUT_PATH.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    size_kb = OUT_PATH.stat().st_size / 1024.0
    print(f"Wrote {OUT_PATH} ({size_kb:.1f} KB), quotes={len(quotes)}, history_syms={len(history)}")


if __name__ == "__main__":
    build_snapshot()
