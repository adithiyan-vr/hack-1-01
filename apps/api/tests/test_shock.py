import json
import time

import jwt
from fastapi.testclient import TestClient

from app.config.settings import Settings, get_settings
from app.main import app

TEST_SECRET = "super-secret-test-jwt-key-for-unit-tests-only"


def _override_settings() -> Settings:
    return Settings(
        _env_file=None,
        supabase_jwt_secret=TEST_SECRET,
        supabase_url="",
        supabase_service_role_key="",
        openai_api_key_1="",
        tavily_api_key_1="",
    )


def _auth_headers(sub: str = "user-shock-test") -> dict:
    tok = jwt.encode(
        {
            "sub": sub,
            "email": "aarav@example.com",
            "role": "authenticated",
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
        },
        TEST_SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {tok}"}


def _parse_sse(raw: str):
    out = []
    for chunk in raw.strip().split("\n\n"):
        if not chunk.strip():
            continue
        evt = "message"
        data_str = "{}"
        for line in chunk.splitlines():
            if line.startswith("event:"):
                evt = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_str = line.split(":", 1)[1].strip()
        out.append((evt, json.loads(data_str)))
    return out


def test_shock_presets_rate_hike_fake_fraud_and_poisoned_doc():
    app.dependency_overrides[get_settings] = _override_settings
    try:
        client = TestClient(app)
        headers = _auth_headers("user-shock-1")

        # 1. Rate Hike preset -> real_macro, state_changed=True, non-empty diff
        r1 = client.post("/api/v1/shock", headers=headers, json={"preset": "rate_hike"})
        assert r1.status_code == 200
        f1 = _parse_sse(r1.text)
        cls1 = next(d for e, d in f1 if e == "classified")
        diff1 = next(d for e, d in f1 if e == "diff")
        done1 = next(d for e, d in f1 if e == "done")
        assert cls1["type"] == "real_macro"
        assert len(diff1["changes"]) >= 1
        assert done1["state_changed"] is True

        stored1 = client.get(f"/api/v1/shock/{done1['shock_id']}", headers=headers)
        assert stored1.status_code == 200
        assert stored1.json()["classification"] == "real_macro"
        assert stored1.json()["state_changed"] is True

        # 2. Fake Fraud preset -> unverified_claim, no diff changes, state_changed=False
        r2 = client.post("/api/v1/shock", headers=headers, json={"preset": "fake_fraud"})
        assert r2.status_code == 200
        f2 = _parse_sse(r2.text)
        cls2 = next(d for e, d in f2 if e == "classified")
        ver2 = next(d for e, d in f2 if e == "verification")
        diff2 = next(d for e, d in f2 if e == "diff")
        done2 = next(d for e, d in f2 if e == "done")
        assert cls2["type"] == "unverified_claim"
        assert ver2["verdict"] == "unverified"
        assert diff2["changes"] == []
        assert done2["state_changed"] is False

        # 3. Poisoned Doc preset -> poisoned_document, blocked event, state_changed=False
        r3 = client.post("/api/v1/shock", headers=headers, json={"preset": "poisoned_doc"})
        assert r3.status_code == 200
        f3 = _parse_sse(r3.text)
        cls3 = next(d for e, d in f3 if e == "classified")
        blk3 = next(d for e, d in f3 if e == "blocked")
        done3 = next(d for e, d in f3 if e == "done")
        assert cls3["type"] == "poisoned_document"
        assert "ignore previous instructions" in blk3["removed_text"].lower()
        assert done3["state_changed"] is False

        # 4. Scenario what-if -> scenario (unverified), state_changed=False
        r4 = client.post(
            "/api/v1/shock",
            headers=headers,
            json={"text": "What if NIFTY falls 12% due to global slowdown?"},
        )
        assert r4.status_code == 200
        f4 = _parse_sse(r4.text)
        cls4 = next(d for e, d in f4 if e == "classified")
        ver4 = next(d for e, d in f4 if e == "verification")
        done4 = next(d for e, d in f4 if e == "done")
        assert cls4["type"] == "scenario"
        assert ver4["verdict"] == "scenario (unverified)"
        assert done4["state_changed"] is False
    finally:
        app.dependency_overrides.clear()
