import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from sklearn.preprocessing import StandardScaler

from app.errors import AppError
from app.forecast.features import FEATURE_COLUMNS, build_ticker_features
from app.market.adapters import fetch_history_df
from app.market.nifty50 import NIFTY_50_COMPANIES, normalize_ticker
from app.schemas import Forecast, ForecastMetricsResponse, ReliabilityBin

logger = logging.getLogger(__name__)

MIN_PROB = 0.05
MAX_PROB = 0.95
EMBARGO_DAYS = 20


def _clip_prob(p: float) -> float:
    return float(np.clip(p, MIN_PROB, MAX_PROB))


def _confidence_from_prob(p: float) -> Literal["low", "medium", "high"]:
    dist = abs(p - 0.5)
    if dist >= 0.12:
        return "high"
    if dist >= 0.05:
        return "medium"
    return "low"


def _compute_reliability_bins(y_true: np.ndarray, y_prob: np.ndarray) -> List[ReliabilityBin]:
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


class PooledForecastModel:
    """Pooled NIFTY 50 logistic regression model with Platt/Isotonic calibration."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.scaler = StandardScaler()
        self.base_clf = LogisticRegression(C=0.5, max_iter=1000, random_state=42)
        self.calibrator_type: Literal["platt", "isotonic"] = "platt"
        self.platt_clf: Optional[LogisticRegression] = None
        self.iso_reg: Optional[IsotonicRegression] = None
        self.trained_at: Optional[str] = None
        self.metrics: Optional[ForecastMetricsResponse] = None
        self.is_trained = False

    def train_from_dataframes(
        self,
        ticker_dfs: Dict[str, pd.DataFrame],
        nifty_df: pd.DataFrame,
    ) -> ForecastMetricsResponse:
        """Train pooled logistic regression and pick best calibrator by validation Brier score."""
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
            raise AppError("UPSTREAM_UNAVAILABLE", "Insufficient market history to train forecast model.", 503)

        pooled = pd.concat(frames, ignore_index=True)
        pooled = pooled.dropna(subset=FEATURE_COLUMNS + ["target"]).sort_values("date").reset_index(drop=True)
        if len(pooled) < 200:
            raise AppError("UPSTREAM_UNAVAILABLE", "Insufficient labeled observations for forecast training.", 503)

        unique_dates = np.sort(pooled["date"].unique())
        split_idx = int(len(unique_dates) * 0.70)
        cal_end_idx = int(len(unique_dates) * 0.85)
        if split_idx < 30 or cal_end_idx <= split_idx + EMBARGO_DAYS:
            split_idx = int(len(unique_dates) * 0.60)
            cal_end_idx = int(len(unique_dates) * 0.80)

        train_end_date = unique_dates[split_idx]
        cal_start_idx = min(split_idx + EMBARGO_DAYS, len(unique_dates) - 2)
        cal_start_date = unique_dates[cal_start_idx]
        val_start_idx = min(cal_end_idx + EMBARGO_DAYS, len(unique_dates) - 1)
        cal_end_date = unique_dates[cal_end_idx]
        val_start_date = unique_dates[val_start_idx]

        train_df = pooled[pooled["date"] <= train_end_date]
        cal_df = pooled[(pooled["date"] >= cal_start_date) & (pooled["date"] <= cal_end_date)]
        val_df = pooled[pooled["date"] >= val_start_date]

        if cal_df.empty or val_df.empty:
            n = len(pooled)
            t_end = int(n * 0.6)
            c_end = int(n * 0.8)
            train_df = pooled.iloc[:t_end]
            cal_df = pooled.iloc[t_end:c_end]
            val_df = pooled.iloc[c_end:]

        X_train = train_df[FEATURE_COLUMNS].to_numpy(dtype=float)
        y_train = train_df["target"].to_numpy(dtype=int)
        X_cal = cal_df[FEATURE_COLUMNS].to_numpy(dtype=float)
        y_cal = cal_df["target"].to_numpy(dtype=int)
        X_val = val_df[FEATURE_COLUMNS].to_numpy(dtype=float)
        y_val = val_df["target"].to_numpy(dtype=int)

        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_cal_s = scaler.transform(X_cal)
        X_val_s = scaler.transform(X_val)

        base_clf = LogisticRegression(C=0.5, max_iter=1000, random_state=42)
        base_clf.fit(X_train_s, y_train)

        cal_logits = base_clf.decision_function(X_cal_s).reshape(-1, 1)
        val_logits = base_clf.decision_function(X_val_s).reshape(-1, 1)

        # Platt scaling (sigmoid)
        platt = LogisticRegression(C=1.0, max_iter=500, random_state=42)
        platt.fit(cal_logits, y_cal)
        val_prob_platt = np.clip(platt.predict_proba(val_logits)[:, 1], MIN_PROB, MAX_PROB)
        brier_platt = float(brier_score_loss(y_val, val_prob_platt))

        # Isotonic calibration
        iso = IsotonicRegression(y_min=MIN_PROB, y_max=MAX_PROB, out_of_bounds="clip")
        iso.fit(cal_logits.ravel(), y_cal)
        val_prob_iso = np.clip(iso.predict(val_logits.ravel()), MIN_PROB, MAX_PROB)
        brier_iso = float(brier_score_loss(y_val, val_prob_iso))

        if brier_iso < brier_platt:
            chosen_type: Literal["platt", "isotonic"] = "isotonic"
            val_probs = val_prob_iso
            chosen_brier = brier_iso
        else:
            chosen_type = "platt"
            val_probs = val_prob_platt
            chosen_brier = brier_platt

        base_rate = float(np.mean(y_train))
        base_rate_probs = np.full_like(y_val, fill_value=_clip_prob(base_rate), dtype=float)
        base_rate_brier = float(brier_score_loss(y_val, base_rate_probs))
        val_log_loss = float(log_loss(y_val, val_probs, labels=[0, 1]))

        metrics = ForecastMetricsResponse(
            brier=round(chosen_brier, 4),
            log_loss=round(val_log_loss, 4),
            base_rate_brier=round(base_rate_brier, 4),
            n=int(len(y_val)),
            reliability_bins=_compute_reliability_bins(y_val, val_probs),
        )

        with self._lock:
            self.scaler = scaler
            self.base_clf = base_clf
            self.calibrator_type = chosen_type
            self.platt_clf = platt
            self.iso_reg = iso
            self.metrics = metrics
            self.trained_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            self.is_trained = True

        logger.info(
            "Forecast model trained: rows=%d val_n=%d calibrator=%s brier=%.4f base_brier=%.4f",
            len(pooled),
            len(y_val),
            chosen_type,
            chosen_brier,
            base_rate_brier,
        )
        return metrics

    def train_live(self, max_tickers: int = 50) -> ForecastMetricsResponse:
        """Download 5y daily bars for NIFTY 50 + ^NSEI and train pooled calibrated model."""
        tickers = [c["ticker"] for c in NIFTY_50_COMPANIES[:max_tickers]]
        logger.info("Downloading 5y daily data for %d NIFTY 50 tickers + ^NSEI...", len(tickers))
        raw = yf.download(
            tickers + ["^NSEI"],
            period="5y",
            interval="1d",
            progress=False,
            group_by="ticker",
            threads=True,
        )
        if raw is None or raw.empty:
            raise AppError("UPSTREAM_UNAVAILABLE", "Failed to download 5y NIFTY 50 training data.", 503)

        has_multi = isinstance(raw.columns, pd.MultiIndex)
        if not has_multi or "^NSEI" not in raw.columns.get_level_values(0):
            nifty_df = fetch_history_df("^NSEI", period="5y")
        else:
            nifty_df = raw["^NSEI"].dropna(subset=["Close"])

        ticker_dfs: Dict[str, pd.DataFrame] = {}
        for t in tickers:
            if has_multi and t in raw.columns.get_level_values(0):
                sub = raw[t].dropna(subset=["Close"])
                if len(sub) >= 120:
                    ticker_dfs[t] = sub

        return self.train_from_dataframes(ticker_dfs, nifty_df)

    def predict_from_dataframes(
        self,
        ticker: str,
        stock_df: pd.DataFrame,
        nifty_df: pd.DataFrame,
    ) -> Forecast:
        """Predict 20-trading-day outperformance probability from OHLCV DataFrames."""
        if not self.is_trained:
            raise AppError("INTERNAL", "Forecast model is not initialized.", status_code=500)

        feat_df = build_ticker_features(stock_df, nifty_df).dropna(subset=FEATURE_COLUMNS)
        if feat_df.empty:
            raise AppError(
                "VALIDATION_ERROR",
                f"Insufficient price history (need >=60 trading days) to forecast {ticker}.",
                status_code=422,
            )

        latest = feat_df.iloc[[-1]][FEATURE_COLUMNS].to_numpy(dtype=float)
        with self._lock:
            scaled = self.scaler.transform(latest)
            logit = self.base_clf.decision_function(scaled).reshape(-1, 1)
            if self.calibrator_type == "isotonic" and self.iso_reg is not None:
                raw_p = float(self.iso_reg.predict(logit.ravel())[0])
            elif self.platt_clf is not None:
                raw_p = float(self.platt_clf.predict_proba(logit)[:, 1][0])
            else:
                raw_p = float(self.base_clf.predict_proba(scaled)[:, 1][0])

        prob = round(_clip_prob(raw_p), 4)
        now = datetime.now(timezone.utc)
        resolves = now + timedelta(days=28)

        return Forecast(
            id=f"fc-{uuid.uuid4().hex[:12]}",
            ticker=normalize_ticker(ticker),
            kind="live",
            horizon_days=20,
            probability=prob,
            baseline_probability=prob,
            llm_adjustment_pp=0.0,
            adjustment_reason=f"Pooled NIFTY 50 logistic regression ({self.calibrator_type} calibrated)",
            confidence=_confidence_from_prob(prob),
            status="awaiting_outcome",
            made_at=now.isoformat().replace("+00:00", "Z"),
            resolves_at=resolves.isoformat().replace("+00:00", "Z"),
            actual_outperformed=None,
        )

    def predict_ticker(self, raw_ticker: str) -> Forecast:
        """Ensure model is trained on pooled NIFTY 50 data and predict for raw_ticker."""
        with self._lock:
            if not self.is_trained:
                self.train_live()

        ticker = normalize_ticker(raw_ticker)
        stock_df = fetch_history_df(ticker, period="1y")
        nifty_df = fetch_history_df("^NSEI", period="1y")
        return self.predict_from_dataframes(ticker, stock_df, nifty_df)

    def get_metrics(self) -> ForecastMetricsResponse:
        with self._lock:
            if not self.is_trained or self.metrics is None:
                self.train_live()
            assert self.metrics is not None
            return self.metrics


forecast_engine = PooledForecastModel()
