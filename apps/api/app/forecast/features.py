from typing import List

import numpy as np
import pandas as pd

FEATURE_COLUMNS: List[str] = [
    "mom_20d",
    "mom_60d",
    "vol_20d",
    "rel_strength_20d",
    "rel_strength_60d",
    "vol_ratio_20_60",
    "rev_5d",
]


def _normalize_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = [c[0] for c in out.columns]
    rename_map = {c: str(c).strip().lower() for c in out.columns}
    out = out.rename(columns=rename_map)

    if "date" not in out.columns:
        out = out.reset_index()
        first_col = out.columns[0]
        out = out.rename(columns={first_col: "date"})

    out["date"] = pd.to_datetime(out["date"]).dt.tz_localize(None)
    out = out.sort_values("date").drop_duplicates(subset=["date"])
    for col in ("open", "high", "low", "close", "volume"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=["close"])
    return out


def build_ticker_features(stock_df: pd.DataFrame, nifty_df: pd.DataFrame) -> pd.DataFrame:
    """Compute leak-free rolling features and 20-trading-day outperformance label vs NIFTY 50."""
    s = _normalize_ohlcv_df(stock_df)
    n = _normalize_ohlcv_df(nifty_df)[["date", "close"]].rename(columns={"close": "nifty_close"})

    merged = pd.merge(s, n, on="date", how="inner").sort_values("date").reset_index(drop=True)
    if merged.empty:
        return merged

    close = merged["close"].astype(float)
    nifty_close = merged["nifty_close"].astype(float)
    volume = merged["volume"].fillna(0.0).astype(float) if "volume" in merged.columns else pd.Series(0.0, index=merged.index)

    daily_ret = close.pct_change()
    merged["mom_20d"] = close.pct_change(20)
    merged["mom_60d"] = close.pct_change(60)
    merged["vol_20d"] = daily_ret.rolling(20, min_periods=20).std() * np.sqrt(252.0)

    nifty_ret_20d = nifty_close.pct_change(20)
    nifty_ret_60d = nifty_close.pct_change(60)
    merged["rel_strength_20d"] = merged["mom_20d"] - nifty_ret_20d
    merged["rel_strength_60d"] = merged["mom_60d"] - nifty_ret_60d

    vol_20_avg = volume.rolling(20, min_periods=20).mean()
    vol_60_avg = volume.rolling(60, min_periods=60).mean()
    merged["vol_ratio_20_60"] = np.where(vol_60_avg > 0, vol_20_avg / vol_60_avg, 1.0)
    merged["rev_5d"] = close.pct_change(5)

    # Forward 20 trading day returns for training/backtesting labels (NaN on latest 20 days)
    merged["stock_fwd_20d"] = close.shift(-20) / close - 1.0
    merged["nifty_fwd_20d"] = nifty_close.shift(-20) / nifty_close - 1.0
    valid_fwd = merged["stock_fwd_20d"].notna() & merged["nifty_fwd_20d"].notna()
    merged["target"] = np.where(
        valid_fwd,
        (merged["stock_fwd_20d"] > merged["nifty_fwd_20d"]).astype(float),
        np.nan,
    )

    return merged
