import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from sklearn.preprocessing import StandardScaler

from app.errors import AppError
from app.forecast.backtest import compute_reliability_bins, run_walk_forward_backtest
from app.forecast.features import FEATURE_COLUMNS, build_ticker_features
from app.forecast.store import forecast_store
from app.market.adapters import fetch_history_df
from app.market.nifty50 import NIFTY_50_COMPANIES, get_company_meta, normalize_ticker
from app.schemas import Forecast, ForecastMetricsResponse

logger = logging.getLogger(__name__)

MIN_PROB = 0.05
MAX_PROB = 0.95
MAX_ADJ_PP = 10.0
EMBARGO_DAYS = 20


def _clip_prob(p: float) -> float:
    return float(np.clip(p, MIN_PROB, MAX_PROB))


def clamp_adjustment_pp(adj_pp: float) -> float:
    return float(np.clip(float(adj_pp), -MAX_ADJ_PP, MAX_ADJ_PP))


def _confidence_from_prob(p: float) -> Literal["low", "medium", "high"]:
    dist = abs(p - 0.5)
    if dist >= 0.12:
        return "high"
    if dist >= 0.05:
        return "medium"
    return "low"


def _default_llm_adjust_lookup(
    ticker: str,
    baseline_prob: float,
    features: Dict[str, float],
) -> Tuple[float, str]:
    """Call M3's optional forecast adjustment hook if present; otherwise return 0 pp."""
    try:
        from app.agents.forecast_adjust import adjust_forecast  # type: ignore

        res = adjust_forecast(ticker=ticker, baseline_probability=baseline_prob, features=features)
        if isinstance(res, dict):
            return float(res.get("adjustment_pp", 0.0)), str(res.get("reason", "Verified signal adjustment"))
        if isinstance(res, tuple) and len(res) >= 2:
            return float(res[0]), str(res[1])
    except ImportError:
        pass
    except Exception as exc:
        logger.warning("LLM forecast adjustment hook failed for %s: %s", ticker, exc)
    return 0.0, "Quant baseline (no LLM adjustment applied)"


def apply_bounded_llm_adjustment(
    baseline_prob: float,
    ticker: str,
    features: Dict[str, float],
    adjust_fn: Optional[Callable[[str, float, Dict[str, float]], Tuple[float, str]]] = None,
) -> Tuple[float, float, str]:
    """Apply bounded (+/-10 pp) adjustment and clamp final probability to [0.05, 0.95]."""
    fn = adjust_fn or _default_llm_adjust_lookup
    try:
        raw_adj, reason = fn(ticker, baseline_prob, features)
    except Exception as exc:
        logger.warning("Forecast adjust_fn failed for %s: %s", ticker, exc)
        raw_adj, reason = 0.0, "Quant baseline (adjustment failed)"

    clamped_adj = round(clamp_adjustment_pp(raw_adj), 1)
    adjusted_prob = round(_clip_prob(baseline_prob + (clamped_adj / 100.0)), 4)
    return adjusted_prob, clamped_adj, (reason or "Quant baseline")[:300]


class PooledForecastModel:
    """Pooled NIFTY 50 logistic regression model with Platt/Isotonic calibration & walk-forward backtest."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.scaler = StandardScaler()
        self.base_clf = LogisticRegression(max_iter=1000, random_state=42)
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
        *,
        run_backtest: bool = True,
    ) -> ForecastMetricsResponse:
        """Train pooled logistic regression, pick best calibrator, and optionally run walk-forward backtest."""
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

        base_clf = LogisticRegression(max_iter=1000, random_state=42)
        base_clf.fit(X_train_s, y_train)

        cal_logits = base_clf.decision_function(X_cal_s).reshape(-1, 1)
        val_logits = base_clf.decision_function(X_val_s).reshape(-1, 1)

        platt = LogisticRegression(max_iter=500, random_state=42)
        platt.fit(cal_logits, y_cal)
        val_prob_platt = np.clip(platt.predict_proba(val_logits)[:, 1], MIN_PROB, MAX_PROB)
        brier_platt = float(brier_score_loss(y_val, val_prob_platt))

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
            reliability_bins=compute_reliability_bins(y_val, val_probs),
        )

        if run_backtest and len(unique_dates) >= 120:
            bt_metrics, bt_items, bt_outcomes = run_walk_forward_backtest(ticker_dfs, nifty_df)
            if bt_metrics.n > 0:
                metrics = bt_metrics
                forecast_store.save_backtest_batch(bt_items, bt_outcomes)

        with self._lock:
            self.scaler = scaler
            self.base_clf = base_clf
            self.calibrator_type = chosen_type
            self.platt_clf = platt
            self.iso_reg = iso
            self.metrics = metrics
            self.trained_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            self.is_trained = True

        forecast_store.set_metrics(metrics)
        logger.info(
            "Forecast model trained: rows=%d val_n=%d calibrator=%s brier=%.4f base_brier=%.4f",
            len(pooled),
            metrics.n,
            chosen_type,
            metrics.brier,
            metrics.base_rate_brier,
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

        return self.train_from_dataframes(ticker_dfs, nifty_df, run_backtest=True)

    def predict_from_dataframes(
        self,
        ticker: str,
        stock_df: pd.DataFrame,
        nifty_df: pd.DataFrame,
        *,
        adjust_fn: Optional[Callable[[str, float, Dict[str, float]], Tuple[float, str]]] = None,
        apply_llm_adjust: bool = True,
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

        latest_series = feat_df.iloc[-1]
        latest = feat_df.iloc[[-1]][FEATURE_COLUMNS].to_numpy(dtype=float)
        feature_dict = {col: round(float(latest_series[col]), 6) for col in FEATURE_COLUMNS}

        with self._lock:
            scaled = self.scaler.transform(latest)
            logit = self.base_clf.decision_function(scaled).reshape(-1, 1)
            if self.calibrator_type == "isotonic" and self.iso_reg is not None:
                raw_p = float(self.iso_reg.predict(logit.ravel())[0])
            elif self.platt_clf is not None:
                raw_p = float(self.platt_clf.predict_proba(logit)[:, 1][0])
            else:
                raw_p = float(self.base_clf.predict_proba(scaled)[:, 1][0])

        baseline_prob = round(_clip_prob(raw_p), 4)
        norm_ticker = normalize_ticker(ticker)

        if apply_llm_adjust:
            prob, adj_pp, adj_reason = apply_bounded_llm_adjustment(
                baseline_prob,
                norm_ticker,
                feature_dict,
                adjust_fn=adjust_fn,
            )
        else:
            prob = baseline_prob
            adj_pp = 0.0
            adj_reason = f"Pooled NIFTY 50 logistic regression ({self.calibrator_type} calibrated)"

        now = datetime.now(timezone.utc)
        resolves = now + timedelta(days=28)

        return Forecast(
            id=str(uuid.uuid4()),
            ticker=norm_ticker,
            kind="live",
            horizon_days=20,
            probability=prob,
            baseline_probability=baseline_prob,
            llm_adjustment_pp=adj_pp,
            adjustment_reason=adj_reason,
            confidence=_confidence_from_prob(prob),
            status="awaiting_outcome",
            made_at=now.isoformat().replace("+00:00", "Z"),
            resolves_at=resolves.isoformat().replace("+00:00", "Z"),
            actual_outperformed=None,
        )

    def predict_ticker(
        self,
        raw_ticker: str,
        *,
        apply_llm_adjust: bool = True,
        persist: bool = True,
    ) -> Forecast:
        """Ensure model is trained on pooled NIFTY 50 data and predict for raw_ticker."""
        with self._lock:
            if not self.is_trained:
                self.train_live()

        ticker = normalize_ticker(raw_ticker)
        stock_df = fetch_history_df(ticker, period="1y")
        nifty_df = fetch_history_df("^NSEI", period="1y")
        fc = self.predict_from_dataframes(
            ticker,
            stock_df,
            nifty_df,
            apply_llm_adjust=apply_llm_adjust,
        )
        if persist:
            forecast_store.save_forecast(fc)
        return fc

    def get_metrics(self) -> ForecastMetricsResponse:
        with self._lock:
            if not self.is_trained or self.metrics is None:
                self.train_live()
            assert self.metrics is not None
            return self.metrics

    def recompute_forecasts(
        self,
        affected_sectors: Dict[str, float],
        *,
        reason: str = "Macro shock sector sensitivity update",
    ) -> List[Dict[str, Any]]:
        """
        M2-14 shock hook: recompute / adjust forecasts for sectors affected by a verified macro event.

        `affected_sectors` maps sector name -> probability shift in percentage points (e.g. {'Financials': -4.0}).
        """
        with self._lock:
            if not self.is_trained:
                self.train_live()

        norm_sectors = {k.strip().lower(): float(v) for k, v in affected_sectors.items()}
        existing_live = {
            f.ticker: f for f in forecast_store.list_forecasts(kind="live", limit=100)
        }

        changes: List[Dict[str, Any]] = []
        for comp in NIFTY_50_COMPANIES:
            sec = comp["sector"]
            shift_pp = norm_sectors.get(sec.lower())
            if shift_pp is None or shift_pp == 0.0:
                continue

            ticker = comp["ticker"]
            prev = existing_live.get(ticker)
            if prev is None:
                try:
                    prev = self.predict_ticker(ticker, apply_llm_adjust=False, persist=False)
                except Exception:
                    continue

            before_prob = prev.probability
            clamped_shift = round(clamp_adjustment_pp(prev.llm_adjustment_pp + shift_pp), 1)
            new_prob = round(_clip_prob(prev.baseline_probability + clamped_shift / 100.0), 4)

            updated = prev.model_copy(
                update={
                    "id": str(uuid.uuid4()),
                    "probability": new_prob,
                    "llm_adjustment_pp": clamped_shift,
                    "adjustment_reason": f"{reason} ({sec} {shift_pp:+.1f} pp)"[:300],
                    "confidence": _confidence_from_prob(new_prob),
                    "made_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                }
            )
            forecast_store.save_forecast(updated)
            changes.append(
                {
                    "ticker": ticker,
                    "name": comp["name"],
                    "sector": sec,
                    "before_probability": before_prob,
                    "after_probability": new_prob,
                    "delta_pp": round((new_prob - before_prob) * 100.0, 2),
                }
            )

        return changes


forecast_engine = PooledForecastModel()


def recompute_forecasts(
    affected_sectors: Dict[str, float],
    *,
    reason: str = "Macro shock sector sensitivity update",
) -> List[Dict[str, Any]]:
    """Module-level M2-14 shock hook callable by M3 shock router."""
    return forecast_engine.recompute_forecasts(affected_sectors, reason=reason)
