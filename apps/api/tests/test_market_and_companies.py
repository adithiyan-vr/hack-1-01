from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.cache import app_cache
from app.main import app
from app.market.nifty50 import NIFTY_50_COMPANIES, normalize_ticker
from app.market.status import compute_market_status

client = TestClient(app)


def test_nifty50_registry_has_50_unique_constituents():
    assert len(NIFTY_50_COMPANIES) == 50
    tickers = {c["ticker"] for c in NIFTY_50_COMPANIES}
    aliases = {c["alias_code"] for c in NIFTY_50_COMPANIES}
    assert len(tickers) == 50
    assert len(aliases) == 50
    assert normalize_ticker("A03") == "HDFCBANK.NS"
    assert normalize_ticker("Company A17") == "WIPRO.NS"


def test_market_status_ist_hours():
    # Monday 10:00 IST == 04:30 UTC -> OPEN
    mon_open = datetime(2026, 12, 7, 4, 30, tzinfo=timezone.utc)
    res_open = compute_market_status(mon_open)
    assert res_open.open is True
    assert res_open.session == "9:15-15:30 IST"
    assert "15:30 IST" in res_open.next_change

    # Monday 08:30 IST == 03:00 UTC -> CLOSED (pre-open)
    mon_pre = datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)
    res_pre = compute_market_status(mon_pre)
    assert res_pre.open is False
    assert "09:15 IST" in res_pre.next_change

    # Saturday 12:00 IST == 06:30 UTC -> CLOSED (opens Mon)
    sat = datetime(2026, 12, 5, 6, 30, tzinfo=timezone.utc)
    res_sat = compute_market_status(sat)
    assert res_sat.open is False
    assert "Mon" in res_sat.next_change


def test_companies_search_by_alias_and_name():
    resp = client.get("/api/v1/companies/search?q=A03")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) >= 1
    assert items[0]["ticker"] == "HDFCBANK.NS"
    assert items[0]["name"] == "HDFC Bank"
    assert items[0]["alias_code"] == "Company A03"

    resp_name = client.get("/api/v1/companies/search?q=Reliance")
    assert resp_name.status_code == 200
    assert resp_name.json()[0]["ticker"] == "RELIANCE.NS"


def test_market_endpoints_use_snapshot_fallback_when_upstream_fails(monkeypatch):
    app_cache.clear()
    monkeypatch.setattr("app.market.adapters._fetch_indices_yfinance", lambda: None)
    monkeypatch.setattr("app.market.adapters._fetch_indices_nsetools", lambda: None)
    monkeypatch.setattr("app.market.adapters._fetch_movers_yfinance", lambda: None)
    monkeypatch.setattr("app.market.adapters._fetch_movers_nsetools", lambda: None)
    monkeypatch.setattr("app.market.adapters._fetch_quote_yfinance", lambda _t: None)
    monkeypatch.setattr("app.market.adapters._fetch_quote_nsetools", lambda _t: None)
    monkeypatch.setattr("app.market.news_client._fetch_tavily_news", lambda _l, _s: [])
    monkeypatch.setattr("app.market.news_client._fetch_yfinance_news", lambda _l: [])

    idx_resp = client.get("/api/v1/market/indices")
    assert idx_resp.status_code == 200
    assert [i["name"] for i in idx_resp.json()["indices"]] == ["NIFTY 50", "SENSEX"]
    assert idx_resp.json()["meta"]["source"] == "snapshot"
    assert idx_resp.json()["meta"]["stale"] is True

    mov_resp = client.get("/api/v1/market/movers")
    assert mov_resp.status_code == 200
    assert len(mov_resp.json()["gainers"]) == 5
    assert len(mov_resp.json()["losers"]) == 5

    quote_resp = client.get("/api/v1/market/quote/A03")
    assert quote_resp.status_code == 200
    assert quote_resp.json()["ticker"] == "HDFCBANK.NS"
    assert quote_resp.json()["price"] > 0

    news_resp = client.get("/api/v1/market/news?limit=5")
    assert news_resp.status_code == 200
    assert len(news_resp.json()["items"]) >= 5
