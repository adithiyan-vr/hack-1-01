import time

import jwt
from fastapi.testclient import TestClient

from app.config.settings import Settings, get_settings
from app.main import app
from app.market.nifty50 import NIFTY_50_COMPANIES
from app.portfolio.engine import portfolio_engine
from app.schemas import DataFreshnessMeta, QuoteResponse

SECRET = "phase2-portfolio-test-secret-at-least-32-bytes"

MOCK_PRICES = {c["ticker"]: 1000.0 for c in NIFTY_50_COMPANIES}


def _auth_headers(user_id: str) -> dict:
    tok = jwt.encode(
        {"sub": user_id, "aud": "authenticated", "exp": int(time.time()) + 3600},
        SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {tok}"}


def _mock_quote(raw_ticker: str) -> QuoteResponse:
    from app.market.nifty50 import get_company_meta, normalize_ticker

    t = normalize_ticker(raw_ticker)
    meta = get_company_meta(t) or {"name": t, "sector": "Equity"}
    return QuoteResponse(
        ticker=t,
        name=meta["name"],
        sector=meta["sector"],
        price=MOCK_PRICES.get(t, 1000.0),
        change=10.0,
        change_pct=1.0,
        day_high=1015.0,
        day_low=990.0,
        volume=100_000,
        meta=DataFreshnessMeta(source="mock", as_of="2026-12-10T00:00:00Z", stale=False, cached=False),
    )


def test_portfolio_limits_enforced_with_409_and_rule_name(monkeypatch):
    uid = "u-pf-limits"
    portfolio_engine.reset_user(uid)
    app.dependency_overrides[get_settings] = lambda: Settings(supabase_jwt_secret=SECRET)
    monkeypatch.setattr("app.portfolio.engine.get_quote", _mock_quote)
    monkeypatch.setattr("app.portfolio.engine.get_supabase_client", lambda: None)

    try:
        client = TestClient(app)
        headers = _auth_headers(uid)

        # 1. Single stock > 20% (buying 25 shares @ 1000 = 25,000 / 100,000 = 25%) -> 409 max_stock_pct
        r1 = client.post("/api/v1/portfolio/trades", json={"ticker": "RELIANCE.NS", "side": "buy", "quantity": 25}, headers=headers)
        assert r1.status_code == 409
        assert r1.json()["error"]["code"] == "LIMIT_VIOLATION"
        assert r1.json()["error"]["details"]["rule"] == "max_stock_pct"

        # 2. Valid buy within 20%: 18 shares of HDFCBANK (Financials, 18%) and 18 of ICICIBANK (Financials -> 36% > 35%) -> 409 max_sector_pct
        ok1 = client.post("/api/v1/portfolio/trades", json={"ticker": "HDFCBANK.NS", "side": "buy", "quantity": 18}, headers=headers)
        assert ok1.status_code == 200
        r2 = client.post("/api/v1/portfolio/trades", json={"ticker": "ICICIBANK.NS", "side": "buy", "quantity": 18}, headers=headers)
        assert r2.status_code == 409
        assert r2.json()["error"]["details"]["rule"] == "max_sector_pct"

        # 3. Build 5 valid holdings across distinct sectors (~19% each = 95% invested, 5% cash)
        # First buy 19 of RELIANCE (Energy), 19 of INFY (IT), 19 of ITC (FMCG), 19 of LT (Industrials)
        for t, qty in [("RELIANCE.NS", 19), ("INFY.NS", 19), ("ITC.NS", 19), ("LT.NS", 19)]:
            res = client.post("/api/v1/portfolio/trades", json={"ticker": t, "side": "buy", "quantity": qty}, headers=headers)
            assert res.status_code == 200

        # Buying 3 more SUNPHARMA (= 97% invested, 3% cash < 5%) -> 409 min_cash_pct
        r3 = client.post("/api/v1/portfolio/trades", json={"ticker": "SUNPHARMA.NS", "side": "buy", "quantity": 3}, headers=headers)
        assert r3.status_code == 409
        assert r3.json()["error"]["details"]["rule"] == "min_cash_pct"

        # Selling all 18 of HDFCBANK drops holdings from 5 -> 4 (< min_holdings 5) -> 409 min_holdings
        r4 = client.post("/api/v1/portfolio/trades", json={"ticker": "HDFCBANK.NS", "side": "sell", "quantity": 18}, headers=headers)
        assert r4.status_code == 409
        assert r4.json()["error"]["details"]["rule"] == "min_holdings"
    finally:
        app.dependency_overrides.clear()


def test_portfolio_max_holdings_and_ai_build(monkeypatch):
    uid = "u-pf-max12"
    portfolio_engine.reset_user(uid)
    app.dependency_overrides[get_settings] = lambda: Settings(supabase_jwt_secret=SECRET)
    monkeypatch.setattr("app.portfolio.engine.get_quote", _mock_quote)
    monkeypatch.setattr("app.portfolio.engine.get_supabase_client", lambda: None)

    try:
        client = TestClient(app)
        headers = _auth_headers(uid)

        # Buy 12 distinct tickers (5 shares each = 60% invested, 40% cash)
        twelve = [c["ticker"] for c in NIFTY_50_COMPANIES[:12]]
        for t in twelve:
            res = client.post("/api/v1/portfolio/trades", json={"ticker": t, "side": "buy", "quantity": 5}, headers=headers)
            assert res.status_code == 200

        # 13th distinct ticker -> 409 max_holdings
        thirteenth = NIFTY_50_COMPANIES[12]["ticker"]
        r13 = client.post("/api/v1/portfolio/trades", json={"ticker": thirteenth, "side": "buy", "quantity": 5}, headers=headers)
        assert r13.status_code == 409
        assert r13.json()["error"]["details"]["rule"] == "max_holdings"

        # AI portfolio builder returns limit-compliant proposal
        ai_res = client.post("/api/v1/portfolio/ai-build", headers=headers)
        assert ai_res.status_code == 200
        body = ai_res.json()
        assert body["within_limits"] is True
        assert 5 <= body["expected_holdings_count"] <= 12
        assert body["expected_cash_pct"] >= 5.0
    finally:
        app.dependency_overrides.clear()
