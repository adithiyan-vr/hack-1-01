import time

import jwt
from fastapi.testclient import TestClient

from app.config.settings import Settings, get_settings
from app.db.client import get_supabase_client
from app.main import app

TEST_SECRET = "super-secret-test-jwt-key-for-unit-tests-only"


def _override_settings() -> Settings:
    return Settings(supabase_jwt_secret=TEST_SECRET, supabase_url="", supabase_service_role_key="")


def test_auth_me_requires_bearer_token():
    app.dependency_overrides[get_settings] = _override_settings
    try:
        client = TestClient(app)
        resp = client.get("/api/v1/auth/me")
        assert resp.status_code == 401
        body = resp.json()
        assert body["error"]["code"] == "UNAUTHENTICATED"
    finally:
        app.dependency_overrides.clear()


def test_auth_me_accepts_valid_hs256_jwt():
    app.dependency_overrides[get_settings] = _override_settings
    try:
        token = jwt.encode(
            {
                "sub": "user-uuid-1234",
                "email": "aarav@example.com",
                "role": "authenticated",
                "aud": "authenticated",
                "exp": int(time.time()) + 3600,
            },
            TEST_SECRET,
            algorithm="HS256",
        )
        client = TestClient(app)
        resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json() == {
            "id": "user-uuid-1234",
            "email": "aarav@example.com",
            "role": "authenticated",
        }
    finally:
        app.dependency_overrides.clear()


def test_auth_me_rejects_expired_jwt():
    app.dependency_overrides[get_settings] = _override_settings
    try:
        token = jwt.encode(
            {
                "sub": "user-uuid-1234",
                "aud": "authenticated",
                "exp": int(time.time()) - 60,
            },
            TEST_SECRET,
            algorithm="HS256",
        )
        client = TestClient(app)
        resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "UNAUTHENTICATED"
    finally:
        app.dependency_overrides.clear()


def test_supabase_client_returns_none_when_unconfigured():
    cfg = Settings(supabase_url="", supabase_service_role_key="")
    assert get_supabase_client(cfg) is None
