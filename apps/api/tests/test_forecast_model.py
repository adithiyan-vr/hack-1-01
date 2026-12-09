import time

import jwt
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.config.settings import Settings, get_settings
from app.forecast.features import FEATURE_COLUMNS, build_ticker_features
from app.forecast.model import PooledForecastModel, forecast_engine
from app.main import app


def _make_synthetic_ohlcv(n_days: int = 320, drift: float = 0.0005, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-01", periods=n_days)
    rets = rng.normal(drift, 0.015, size=n_days)
    close = 1000.0 * np.cumprod(1.0 + rets)
    return pd.DataFrame(
        {
            "Date": dates,
            "Open": close * 0.995,
            "High": close * 1.01,
            "Low": close * 0.99,
            "Close": close,
            "Volume": rng.integers(500_000, 3_000_000, size=n_days),
        }
    )


def test_build_ticker_features_and_pooled_forecast_model():
    nifty_df = _make_synthetic_ohlcv(n_days=320, drift=0.0003, seed=10)
    ticker_dfs = {
        "RELIANCE.NS": _make_synthetic_ohlcv(n_days=320, drift=0.0007, seed=11),
        "TCS.NS": _make_synthetic_ohlcv(n_days=320, drift=0.0004, seed=12),
        "HDFCBANK.NS": _make_synthetic_ohlcv(n_days=320, drift=0.0005, seed=13),
        "INFY.NS": _make_synthetic_ohlcv(n_days=320, drift=0.0002, seed=14),
    }

    feat = build_ticker_features(ticker_dfs["RELIANCE.NS"], nifty_df)
    for col in FEATURE_COLUMNS:
        assert col in feat.columns
    # Last 20 rows must have NaN target so there is no forward-looking leakage on live date
    assert feat["target"].iloc[-20:].isna().all()
    assert feat["target"].iloc[60:-20].notna().all()

    model = PooledForecastModel()
    metrics = model.train_from_dataframes(ticker_dfs, nifty_df)
    assert 0.0 <= metrics.brier <= 1.0
    assert metrics.n > 0
    assert len(metrics.reliability_bins) > 0

    fc = model.predict_from_dataframes("RELIANCE.NS", ticker_dfs["RELIANCE.NS"], nifty_df)
    assert fc.ticker == "RELIANCE.NS"
    assert fc.horizon_days == 20
    assert 0.05 <= fc.probability <= 0.95
    assert fc.baseline_probability == fc.probability
    assert fc.llm_adjustment_pp == 0.0


def test_forecast_endpoint_requires_auth_and_returns_prediction(monkeypatch):
    secret = "forecast-test-secret"
    app.dependency_overrides[get_settings] = lambda: Settings(supabase_jwt_secret=secret)

    nifty_df = _make_synthetic_ohlcv(n_days=260, drift=0.0003, seed=20)
    stock_df = _make_synthetic_ohlcv(n_days=260, drift=0.0006, seed=21)
    forecast_engine.train_from_dataframes(
        {
            "RELIANCE.NS": stock_df,
            "HDFCBANK.NS": _make_synthetic_ohlcv(n_days=260, drift=0.0004, seed=22),
            "INFY.NS": _make_synthetic_ohlcv(n_days=260, drift=0.0005, seed=23),
        },
        nifty_df,
    )
    monkeypatch.setattr(
        "app.forecast.model.fetch_history_df",
        lambda ticker, period="1y": nifty_df if ticker == "^NSEI" else stock_df,
    )

    try:
        client = TestClient(app)
        unauth = client.post("/api/v1/forecasts/RELIANCE.NS/generate")
        assert unauth.status_code == 401

        token = jwt.encode(
            {"sub": "u-1", "aud": "authenticated", "exp": int(time.time()) + 3600},
            secret,
            algorithm="HS256",
        )
        ok = client.post(
            "/api/v1/forecasts/RELIANCE.NS/generate",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["ticker"] == "RELIANCE.NS"
        assert 0.05 <= body["probability"] <= 0.95
    finally:
        app.dependency_overrides.clear()
