import time
from datetime import datetime, timedelta, timezone

import jwt
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.config.settings import Settings, get_settings
from app.forecast.backtest import run_walk_forward_backtest
from app.forecast.model import apply_bounded_llm_adjustment, forecast_engine, recompute_forecasts
from app.forecast.store import forecast_store
from app.main import app
from app.schemas import Forecast

SECRET = "phase2-forecast-test-secret-at-least-32-bytes"


def _auth_headers(sub: str = "u-fc-test") -> dict:
    tok = jwt.encode(
        {"sub": sub, "aud": "authenticated", "exp": int(time.time()) + 3600},
        SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {tok}"}


def _make_ohlcv(n_days: int = 340, drift: float = 0.0005, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", periods=n_days)
    rets = rng.normal(drift, 0.014, size=n_days)
    close = 1000.0 * np.cumprod(1.0 + rets)
    return pd.DataFrame(
        {
            "Date": dates,
            "Open": close * 0.995,
            "High": close * 1.01,
            "Low": close * 0.99,
            "Close": close,
            "Volume": rng.integers(800_000, 3_000_000, size=n_days),
        }
    )


def test_walk_forward_backtest_with_embargo_and_metrics():
    nifty = _make_ohlcv(n_days=340, drift=0.0002, seed=10)
    dfs = {
        "RELIANCE.NS": _make_ohlcv(n_days=340, drift=0.0008, seed=11),
        "HDFCBANK.NS": _make_ohlcv(n_days=340, drift=0.0005, seed=12),
        "INFY.NS": _make_ohlcv(n_days=340, drift=0.0003, seed=13),
        "TCS.NS": _make_ohlcv(n_days=340, drift=0.0004, seed=14),
    }
    metrics, items, outcomes = run_walk_forward_backtest(
        dfs, nifty, min_train_days=140, step_days=21, embargo_days=20
    )
    assert metrics.n > 0
    assert 0.0 <= metrics.brier <= 1.0
    assert 0.0 <= metrics.base_rate_brier <= 1.0
    assert len(metrics.reliability_bins) > 0
    assert len(items) > 0
    assert all(it.kind == "backtest" and it.status == "resolved" for it in items)
    assert len(outcomes) == len(items)


def test_bounded_llm_adjustment_clamping():
    prob_hi, adj_hi, _ = apply_bounded_llm_adjustment(
        0.90,
        "RELIANCE.NS",
        {},
        adjust_fn=lambda _t, _b, _f: (25.0, "Overly bullish"),
    )
    assert adj_hi == 10.0
    assert prob_hi == 0.95  # clamped at 95%

    prob_lo, adj_lo, _ = apply_bounded_llm_adjustment(
        0.08,
        "RELIANCE.NS",
        {},
        adjust_fn=lambda _t, _b, _f: (-35.0, "Overly bearish"),
    )
    assert adj_lo == -10.0
    assert prob_lo == 0.05  # clamped at 5%


def test_internal_forecast_resolver_resolves_backdated_forecast(monkeypatch):
    forecast_store.clear()
    app.dependency_overrides[get_settings] = lambda: Settings(
        supabase_jwt_secret=SECRET,
        cron_secret="cron-secret-test-value",
    )

    made_dt = datetime.now(timezone.utc) - timedelta(days=45)
    resolves_dt = datetime.now(timezone.utc) - timedelta(days=10)
    due_fc = Forecast(
        id="fc-due-1",
        ticker="RELIANCE.NS",
        kind="live",
        horizon_days=20,
        probability=0.65,
        baseline_probability=0.65,
        llm_adjustment_pp=0.0,
        adjustment_reason="Test due forecast",
        confidence="high",
        status="awaiting_outcome",
        made_at=made_dt.isoformat().replace("+00:00", "Z"),
        resolves_at=resolves_dt.isoformat().replace("+00:00", "Z"),
        actual_outperformed=None,
    )
    forecast_store.save_forecast(due_fc, persist_supabase=False)

    dates = pd.bdate_range(made_dt.date() - timedelta(days=5), datetime.now(timezone.utc).date())
    stock_df = pd.DataFrame({"Date": dates, "Close": np.linspace(1000.0, 1150.0, len(dates))})
    nifty_df = pd.DataFrame({"Date": dates, "Close": np.linspace(24000.0, 24200.0, len(dates))})
    monkeypatch.setattr(
        "app.forecast.resolver.fetch_history_df",
        lambda ticker, period="2y": nifty_df if ticker == "^NSEI" else stock_df,
    )

    try:
        client = TestClient(app)
        forbidden = client.post("/api/v1/internal/forecasts/resolve", headers={"X-Cron-Secret": "wrong"})
        assert forbidden.status_code == 403

        ok = client.post(
            "/api/v1/internal/forecasts/resolve",
            headers={"X-Cron-Secret": "cron-secret-test-value"},
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["resolved"] == 1
        assert body["results"][0]["outperformed"] is True

        listed = client.get("/api/v1/forecasts?ticker=RELIANCE.NS", headers=_auth_headers())
        assert listed.status_code == 200
        resolved_row = next(f for f in listed.json() if f["id"] == "fc-due-1")
        assert resolved_row["status"] == "resolved"
        assert resolved_row["actual_outperformed"] is True
    finally:
        app.dependency_overrides.clear()


def test_recompute_forecasts_shock_hook(monkeypatch):
    forecast_store.clear()
    nifty = _make_ohlcv(n_days=280, drift=0.0002, seed=30)
    hdfc = _make_ohlcv(n_days=280, drift=0.0004, seed=31)
    forecast_engine.train_from_dataframes(
        {
            "HDFCBANK.NS": hdfc,
            "RELIANCE.NS": _make_ohlcv(n_days=280, drift=0.0005, seed=32),
            "INFY.NS": _make_ohlcv(n_days=280, drift=0.0003, seed=33),
        },
        nifty,
        run_backtest=False,
    )
    monkeypatch.setattr(
        "app.forecast.model.fetch_history_df",
        lambda ticker, period="1y": nifty if ticker == "^NSEI" else hdfc,
    )
    changes = recompute_forecasts({"Financials": -4.0}, reason="RBI +25 bps rate hike")
    assert len(changes) > 0
    assert any(c["ticker"] == "HDFCBANK.NS" and c["delta_pp"] < 0 for c in changes)
