import time

import jwt
from fastapi.testclient import TestClient

from app.config.settings import Settings, get_settings
from app.main import app
from app.ops.activity import record_activity
from app.ops.rate_limit import SlidingWindowRateLimiter, user_rate_limiter

SECRET = "phase2-ops-test-secret-at-least-32-bytes"


def _auth_headers(uid: str = "u-ops") -> dict:
    tok = jwt.encode(
        {"sub": uid, "aud": "authenticated", "exp": int(time.time()) + 3600},
        SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {tok}"}


def test_rate_limiter_enforces_429():
    now = [100.0]
    limiter = SlidingWindowRateLimiter(time_fn=lambda: now[0])
    limiter.check("u1", limit_per_min=2)
    limiter.check("u1", limit_per_min=2)
    try:
        limiter.check("u1", limit_per_min=2)
        assert False, "Expected AppError 429"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 429
        assert getattr(exc, "code", None) == "RATE_LIMITED"

    now[0] = 161.0
    limiter.check("u1", limit_per_min=2)


def test_activity_and_watchlist_endpoints(monkeypatch):
    user_rate_limiter.reset()
    app.dependency_overrides[get_settings] = lambda: Settings(supabase_jwt_secret=SECRET, rate_limit_per_min=60)
    monkeypatch.setattr("app.ops.activity.get_supabase_client", lambda: None)
    monkeypatch.setattr("app.routers.watchlist.get_supabase_client", lambda: None)

    try:
        client = TestClient(app)
        headers = _auth_headers("u-ops-1")

        record_activity(
            user_id="u-ops-1",
            request_id="req-act-1",
            agent="risk",
            action="stress_test",
            summary="Simulated -10% market shock",
        )
        act = client.get("/api/v1/activity?limit=5", headers=headers)
        assert act.status_code == 200
        assert any(item["action"] == "stress_test" for item in act.json())

        add_w = client.post("/api/v1/watchlist", json={"ticker": "A03"}, headers=headers)
        assert add_w.status_code == 200
        assert add_w.json()["ticker"] == "HDFCBANK.NS"

        lst_w = client.get("/api/v1/watchlist", headers=headers)
        assert lst_w.status_code == 200
        assert any(w["ticker"] == "HDFCBANK.NS" for w in lst_w.json())

        del_w = client.delete("/api/v1/watchlist/HDFCBANK.NS", headers=headers)
        assert del_w.status_code == 204
    finally:
        app.dependency_overrides.clear()
