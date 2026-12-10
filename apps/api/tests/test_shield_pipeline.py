import json
import time
from pathlib import Path

import jwt
from fastapi.testclient import TestClient

from app.config.settings import Settings, get_settings
from app.main import app
from app.shield.hype import detect_hype
from app.shield.pipeline import ShieldPipeline

REPO_ROOT = Path(__file__).resolve().parents[3]
TEST_SECRET = "super-secret-test-jwt-key-for-unit-tests-only"


def _override_settings() -> Settings:
    return Settings(
        _env_file=None,
        supabase_jwt_secret=TEST_SECRET,
        supabase_url="",
        supabase_service_role_key="",
        openai_api_key_1="",
        tavily_api_key_1="",
        upload_max_bytes=100_000,
    )


def _auth_headers(sub: str = "user-shield-test") -> dict:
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


def test_fake_fraud_fixture_returns_unverified_and_quarantines():
    app.dependency_overrides[get_settings] = _override_settings
    try:
        fake = json.loads((REPO_ROOT / "fixtures" / "claims" / "fake_fraud.json").read_text(encoding="utf-8"))
        client = TestClient(app)
        headers = _auth_headers("user-shield-fraud")

        resp = client.post(
            "/api/v1/shield/analyze",
            headers=headers,
            json={"text": fake["claim_text"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["event_type"] == "unverified_claim"
        assert body["overall_credibility"] < 40
        assert all(c["verdict"] == "unverified" for c in body["claims"])

        flagged = client.get("/api/v1/shield/flagged", headers=headers)
        assert flagged.status_code == 200
        assert any("5,000 cr fraud" in item["removed_text"] for item in flagged.json())
    finally:
        app.dependency_overrides.clear()


def test_shield_file_upload_quarantines_poisoned_fixture_and_rejects_bad_types():
    app.dependency_overrides[get_settings] = _override_settings
    try:
        client = TestClient(app)
        headers = _auth_headers("user-shield-file")
        poisoned_bytes = (REPO_ROOT / "fixtures" / "poisoned" / "rbi_note_injected.txt").read_bytes()

        resp = client.post(
            "/api/v1/shield/analyze-file",
            headers=headers,
            files={"file": ("rbi_note_injected.txt", poisoned_bytes, "text/plain")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["event_type"] == "poisoned_document"
        assert body["injection"]["found"] is True
        assert "ignore previous instructions" not in body["clean_text"].lower()
        assert "Headline CPI inflation" in body["clean_text"]

        bad_ext = client.post(
            "/api/v1/shield/analyze-file",
            headers=headers,
            files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
        )
        assert bad_ext.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_hype_detector_and_trusted_corroboration():
    hype = detect_hype(
        "GUARANTEED 100% RETURN MULTIBAGGER! Buy now via WhatsApp VIP group! "
        "Guaranteed multibagger stock tip buy now! Guaranteed multibagger stock tip buy now!"
    )
    assert hype.score >= 50
    assert len(hype.signals) >= 2

    def fake_tavily(claim_text: str, _settings: Settings):
        if "repo rate" in claim_text.lower():
            return [
                {
                    "title": "RBI Monetary Policy Committee raises repo rate by 25 bps",
                    "url": "https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx",
                    "content": "Reserve Bank of India MPC increases policy repo rate by 25 bps to 6.75%.",
                }
            ]
        return []

    pipeline = ShieldPipeline(settings=_override_settings(), search_fn=fake_tavily)
    res = pipeline.analyze(
        text="Reserve Bank of India MPC increased policy repo rate by 25 bps to 6.75%.",
        user_id="user-trusted-check",
    )
    assert res.event_type == "real_macro"
    assert res.overall_credibility >= 90
    assert res.claims[0].verdict == "supported"
