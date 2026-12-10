import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd

from app.forecast.store import forecast_store
from app.market.adapters import fetch_history_df

logger = logging.getLogger(__name__)


def _extract_close_on_or_after(df: pd.DataFrame, target_dt: datetime) -> Optional[float]:
    if df is None or df.empty:
        return None
    close_col = "Close" if "Close" in df.columns else "close"
    if close_col not in df.columns:
        return None

    date_col = "Date" if "Date" in df.columns else ("date" if "date" in df.columns else None)
    if date_col is not None:
        dates = pd.to_datetime(df[date_col])
        closes = pd.to_numeric(df[close_col], errors="coerce")
        valid = pd.DataFrame({"dt": dates, "close": closes}).dropna()
    else:
        dates = pd.to_datetime(df.index)
        closes = pd.to_numeric(df[close_col], errors="coerce")
        valid = pd.DataFrame({"dt": dates, "close": closes}).dropna()

    if valid.empty:
        return None

    valid = valid.sort_values("dt")
    target_date = target_dt.date()
    for _, row in valid.iterrows():
        if row["dt"].date() >= target_date:
            return float(row["close"])
    return float(valid["close"].iloc[-1])


def resolve_due_forecasts(now_utc: Optional[datetime] = None) -> Dict[str, Any]:
    """Resolve all awaiting_outcome forecasts whose resolves_at <= now_utc."""
    now = now_utc or datetime.now(timezone.utc)
    due = forecast_store.list_due_forecasts(now)
    resolved_items: List[Dict[str, Any]] = []

    if not due:
        return {"checked": 0, "resolved": 0, "results": []}

    nifty_df = fetch_history_df("^NSEI", period="2y")

    for fc in due:
        try:
            made_dt = datetime.fromisoformat(fc.made_at.replace("Z", "+00:00"))
            res_dt = datetime.fromisoformat(fc.resolves_at.replace("Z", "+00:00"))
            stock_df = fetch_history_df(fc.ticker, period="2y")

            start_s = _extract_close_on_or_after(stock_df, made_dt)
            end_s = _extract_close_on_or_after(stock_df, res_dt)
            start_n = _extract_close_on_or_after(nifty_df, made_dt)
            end_n = _extract_close_on_or_after(nifty_df, res_dt)

            if not all(v and v > 0 for v in (start_s, end_s, start_n, end_n)):
                continue

            stock_ret = (float(end_s) / float(start_s)) - 1.0  # type: ignore[arg-type]
            index_ret = (float(end_n) / float(start_n)) - 1.0  # type: ignore[arg-type]
            outperformed = bool(stock_ret > index_ret)
            brier = float((fc.probability - int(outperformed)) ** 2)
            resolved_iso = now.isoformat().replace("+00:00", "Z")

            forecast_store.mark_resolved(
                fc.id,
                stock_return=stock_ret,
                index_return=index_ret,
                outperformed=outperformed,
                brier=brier,
                resolved_at=resolved_iso,
            )
            resolved_items.append(
                {
                    "forecast_id": fc.id,
                    "ticker": fc.ticker,
                    "stock_return": round(stock_ret, 4),
                    "index_return": round(index_ret, 4),
                    "outperformed": outperformed,
                    "brier": round(brier, 6),
                }
            )
        except Exception as exc:
            logger.warning("Failed to resolve forecast %s (%s): %s", fc.id, fc.ticker, exc)

    return {
        "checked": len(due),
        "resolved": len(resolved_items),
        "results": resolved_items,
    }
