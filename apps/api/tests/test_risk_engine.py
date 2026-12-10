import time

import jwt
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.config.settings import Settings, get_settings
from app.main import app
from app.risk.engine import (
    compute_annualized_vol_pct,
    compute_beta,
    compute_hhi_and_diversification,
    compute_max_drawdown_pct,
    portfolio_risk_diff,
)

SECRET = "phase2-risk-test-secret-at-least-32-bytes"


def _auth_headers(uid: str = "u-risk") -> dict:
    tok = jwt.encode(
        {"sub": uid, "aud": "authenticated", "exp": int(time.time()) + 3600},
        SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {tok}"}


def test_deterministic_risk_math_known_values():
    # +10%, -20%, +5% -> wealth [1.10, 0.88, 0.924], max drawdown = (0.88/1.10 - 1)*100 = -20.0%
    r = pd.Series([0.10, -0.20, 0.05])
    assert compute_max_drawdown_pct(r) == -20.0

    # Constant alternating +/-1% returns -> sample std > 0, exact analytical match
    alt = pd.Series([0.01, -0.01] * 50)
    expected_vol = round(float(alt.std(ddof=1) * np.sqrt(252)) * 100.0, 2)
    assert compute_annualized_vol_pct(alt) == expected_vol

    # Exact beta = 1.5 when asset_ret = 1.5 * market_ret
    mkt = pd.Series([0.01, -0.02, 0.015, -0.005, 0.02, -0.01])
    asset = 1.5 * mkt
    assert compute_beta(asset, mkt) == 1.5

    # Equal 4-asset portfolio: HHI = 4 * 0.25^2 = 0.25, diversification = 75
    hhi, div_score = compute_hhi_and_diversification([0.25, 0.25, 0.25, 0.25])
    assert hhi == 0.25
    assert div_score == 75


def test_risk_endpoints_and_shock_diff(monkeypatch):
    app.dependency_overrides[get_settings] = lambda: Settings(supabase_jwt_secret=SECRET)
    dates = pd.bdate_range("2026-01-01", periods=60)
    rng = np.random.default_rng(99)
    mkt_ret = rng.normal(0.0005, 0.01, size=len(dates))
    mkt_close = 24000.0 * np.cumprod(1.0 + mkt_ret)
    stock_close = 1000.0 * np.cumprod(1.0 + 1.2 * mkt_ret)

    def _fake_hist(ticker: str, period: str = "1y") -> pd.DataFrame:
        c = mkt_close if ticker == "^NSEI" else stock_close
        return pd.DataFrame({"Date": dates, "Close": c})

    monkeypatch.setattr("app.risk.engine.fetch_history_df", _fake_hist)
    monkeypatch.setattr("app.portfolio.engine.get_supabase_client", lambda: None)

    try:
        client = TestClient(app)
        headers = _auth_headers()

        summary = client.get("/api/v1/risk/summary", headers=headers)
        assert summary.status_code == 200
        s_body = summary.json()
        assert s_body["beta_vs_nifty"] > 0
        assert len(s_body["assumptions"]) >= 2

        stress_nl = client.post(
            "/api/v1/risk/stress",
            json={"scenario_text": "What if RBI hikes rates by 50 bps?"},
            headers=headers,
        )
        assert stress_nl.status_code == 200
        st = stress_nl.json()
        assert st["scenario_type"] == "rate_hike"
        assert st["projected_value_inr"] != 100000.0

        diff = portfolio_risk_diff("u-risk", rate_hike_bps=25.0)
        assert "before" in diff and "after" in diff and len(diff["changes"]) >= 1
    finally:
        app.dependency_overrides.clear()
