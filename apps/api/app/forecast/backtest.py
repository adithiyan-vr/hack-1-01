import uuid
from datetime import timedelta
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from sklearn.preprocessing import StandardScaler

from app.forecast.features import FEATURE_COLUMNS, build_ticker_features
from app.schemas import Forecast, ForecastMetricsResponse, ReliabilityBin

MIN_PROB = 0.05
MAX_PROB = 0.95


def _clip_prob(p: float) -> float:
    return float(np.clip(p, MIN_PROB, MAX_PROB))


def _confidence_from_prob(p: float) -> str:
    dist = abs(p - 0.5)
    if dist >= 0.12:
        return "high"
    if dist >= 0.05:
        return "medium"
    return "low"


def compute_reliability_bins(y_true: np.ndarray, y_prob: np.ndarray) -> List[ReliabilityBin]:
    edges = [(0.05, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 0.96)]
    labels = ["0.05–0.2", "0.2–0.4", "0.4–0.6", "0.6–0.8", "0.8–0.95"]
    bins: List[ReliabilityBin] = []
    for (lo, hi), label in zip(edges, labels):
        mask = (y_prob >= lo) & (y_prob < hi)
        cnt = int(np.sum(mask))
        if cnt == 0:
            continue
        bins.append(
            ReliabilityBin(
                bin_label=label,
                predicted_mean=round(float(np.mean(y_prob[mask])), 4),
                observed_freq=round(float(np.mean(y_true[mask])), 4),
                count=cnt,
            )
        )
    return bins


def run_walk_forward_backtest(
    ticker_dfs: Dict[str, pd.DataFrame],
    nifty_df: pd.DataFrame,
    *,
    min_train_days: int = 180,
    step_days: int = 21,
    embargo_days: int = 20,
    max_stored_records: int = 40,
) -> Tuple[ForecastMetricsResponse, List[Forecast], Dict[str, dict]]:
    """
    Expanding-window walk-forward backtest with strict 20-trading-day embargo.

    Retrains monthly (every `step_days` trading days) using only data whose
    20-day forward labels resolved strictly before each test date (`t_idx - embargo_days`).
    """
    frames: List[pd.DataFrame] = []
    for ticker, df in ticker_dfs.items():
        if df is None or df.empty:
            continue
        feat_df = build_ticker_features(df, nifty_df)
        if feat_df.empty:
            continue
        feat_df["ticker"] = ticker
        frames.append(feat_df)

    if not frames:
        return (
            ForecastMetricsResponse(brier=0.25, log_loss=0.693, base_rate_brier=0.25, n=0, reliability_bins=[]),
            [],
            {},
        )

    pooled = pd.concat(frames, ignore_index=True)
    pooled = pooled.dropna(subset=FEATURE_COLUMNS + ["target"]).sort_values("date").reset_index(drop=True)
    unique_dates = np.sort(pooled["date"].unique())

    if len(unique_dates) < min_train_days + embargo_days + 5:
        min_train_days = max(60, int(len(unique_dates) * 0.45))

    y_true_all: List[int] = []
    y_prob_all: List[float] = []
    base_prob_all: List[float] = []
    sample_rows: List[Tuple[Forecast, dict]] = []

    for test_idx in range(min_train_days + embargo_days, len(unique_dates), step_days):
        train_cutoff_date = unique_dates[test_idx - embargo_days]
        test_date = unique_dates[test_idx]

        train_df = pooled[pooled["date"] <= train_cutoff_date]
        test_df = pooled[pooled["date"] == test_date]
        if len(train_df) < 80 or test_df.empty:
            continue

        y_train = train_df["target"].to_numpy(dtype=int)
        if len(np.unique(y_train)) < 2:
            continue

        X_train = train_df[FEATURE_COLUMNS].to_numpy(dtype=float)
        X_test = test_df[FEATURE_COLUMNS].to_numpy(dtype=float)
        y_test = test_df["target"].to_numpy(dtype=int)

        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_test_s = scaler.transform(X_test)

        clf = LogisticRegression(max_iter=1000, random_state=42)
        clf.fit(X_train_s, y_train)
        probs = np.clip(clf.predict_proba(X_test_s)[:, 1], MIN_PROB, MAX_PROB)

        base_rate = _clip_prob(float(np.mean(y_train)))
        for row_idx, (_, row) in enumerate(test_df.iterrows()):
            p = round(float(probs[row_idx]), 4)
            actual = bool(int(y_test[row_idx]) == 1)
            y_true_all.append(int(actual))
            y_prob_all.append(p)
            base_prob_all.append(base_rate)

            made_dt = pd.Timestamp(row["date"]).to_pydatetime()
            resolves_dt = made_dt + timedelta(days=28)
            made_iso = made_dt.strftime("%Y-%m-%dT10:00:00Z")
            res_iso = resolves_dt.strftime("%Y-%m-%dT10:00:00Z")
            fid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"bt-{row['ticker']}-{made_iso}"))
            brier_val = (p - int(actual)) ** 2
            fc = Forecast(
                id=fid,
                ticker=str(row["ticker"]),
                kind="backtest",
                horizon_days=20,
                probability=p,
                baseline_probability=p,
                llm_adjustment_pp=0.0,
                adjustment_reason="Walk-forward quant baseline (20-day embargo, expanding window).",
                confidence=_confidence_from_prob(p),  # type: ignore[arg-type]
                status="resolved",
                made_at=made_iso,
                resolves_at=res_iso,
                actual_outperformed=actual,
            )
            outcome = {
                "forecast_id": fid,
                "stock_return": round(float(row.get("stock_fwd_20d", 0.0)), 4),
                "index_return": round(float(row.get("nifty_fwd_20d", 0.0)), 4),
                "outperformed": actual,
                "brier": round(float(brier_val), 6),
                "resolved_at": res_iso,
            }
            sample_rows.append((fc, outcome))

    if not y_true_all:
        return (
            ForecastMetricsResponse(brier=0.25, log_loss=0.693, base_rate_brier=0.25, n=0, reliability_bins=[]),
            [],
            {},
        )

    y_t = np.asarray(y_true_all, dtype=int)
    y_p = np.asarray(y_prob_all, dtype=float)
    y_b = np.asarray(base_prob_all, dtype=float)

    metrics = ForecastMetricsResponse(
        brier=round(float(brier_score_loss(y_t, y_p)), 4),
        log_loss=round(float(log_loss(y_t, y_p, labels=[0, 1])), 4),
        base_rate_brier=round(float(brier_score_loss(y_t, y_b)), 4),
        n=int(len(y_t)),
        reliability_bins=compute_reliability_bins(y_t, y_p),
    )

    recent_samples = sample_rows[-max_stored_records:]
    forecasts_out = [fc for fc, _ in recent_samples]
    outcomes_out = {fc.id: out for fc, out in recent_samples}
    return metrics, forecasts_out, outcomes_out
