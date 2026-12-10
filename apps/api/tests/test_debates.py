import json
import time

import jwt
from fastapi.testclient import TestClient

from app.agents.debate import DebateOrchestrator
from app.citations.verifier import ClaimItem, EvidenceItem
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


def _auth_headers(sub: str = "user-debate-test") -> dict:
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


def test_debate_lifecycle_streams_two_rounds_verdict_and_persists(monkeypatch):
    app.dependency_overrides[get_settings] = _override_settings
    monkeypatch.setattr(
        "app.agents.research._fetch_yfinance_fundamentals",
        lambda _ticker: {"summary": "HDFC Bank is a leading private sector bank in India.", "revenue_growth": 0.14},
    )
    try:
        client = TestClient(app)
        headers = _auth_headers("user-debate-1")

        create_resp = client.post(
            "/api/v1/debates",
            headers=headers,
            json={"ticker": "HDFCBANK.NS", "mode": "thesis"},
        )
        assert create_resp.status_code == 200
        debate_id = create_resp.json()["debate_id"]

        stream_resp = client.get(f"/api/v1/debates/{debate_id}/stream", headers=headers)
        assert stream_resp.status_code == 200
        assert "text/event-stream" in stream_resp.headers.get("content-type", "")

        frames = _parse_sse(stream_resp.text)
        events = [e for e, _ in frames]
        assert events.count("round") == 2
        msg_frames = [d for e, d in frames if e == "message"]
        assert len(msg_frames) == 6
        assert [m["agent"] for m in msg_frames[:3]] == ["bull", "bear", "neutral"]
        assert [m["round"] for m in msg_frames] == [1, 1, 1, 2, 2, 2]
        assert all(0.0 <= m["verified_ratio"] <= 1.0 for m in msg_frames)

        verdict_frames = [d for e, d in frames if e == "verdict"]
        assert len(verdict_frames) == 1
        assert verdict_frames[0]["stance"] in ("favourable", "unfavourable", "mixed")
        assert 0.05 <= verdict_frames[0]["probability"] <= 0.95
        assert len(verdict_frames[0]["change_my_mind"]) >= 1
        assert frames[-1][0] == "done"

        # Persisted transcript accessible via GET /debates and GET /debates/{id}
        list_resp = client.get("/api/v1/debates", headers=headers)
        assert list_resp.status_code == 200
        assert any(d["id"] == debate_id for d in list_resp.json())

        get_resp = client.get(f"/api/v1/debates/{debate_id}", headers=headers)
        assert get_resp.status_code == 200
        detail = get_resp.json()
        assert len(detail["messages"]) == 6
        assert detail["verdict"] is not None
    finally:
        app.dependency_overrides.clear()


def test_claim_check_debate_requires_claim_text_and_checks_rumor():
    app.dependency_overrides[get_settings] = _override_settings
    try:
        client = TestClient(app)
        headers = _auth_headers("user-debate-2")

        bad = client.post(
            "/api/v1/debates",
            headers=headers,
            json={"ticker": "HDFCBANK.NS", "mode": "claim_check"},
        )
        assert bad.status_code == 422

        ok = client.post(
            "/api/v1/debates",
            headers=headers,
            json={
                "ticker": "HDFCBANK.NS",
                "mode": "claim_check",
                "claim_text": "Company X promoters arrested for Rs 5,000 cr fraud",
            },
        )
        assert ok.status_code == 200
        did = ok.json()["debate_id"]

        stream_resp = client.get(f"/api/v1/debates/{did}/stream", headers=headers)
        assert stream_resp.status_code == 200
        frames = _parse_sse(stream_resp.text)
        verdict = next(d for e, d in frames if e == "verdict")
        assert verdict["stance"] == "unfavourable"
    finally:
        app.dependency_overrides.clear()


def test_debate_flags_message_when_claim_cannot_be_verified():
    # Direct unit test of per-message verification flagging logic
    ev = EvidenceItem(
        id="ev-1",
        source_type="filing",
        passage="Revenue rose 7.2% YoY.",
        source_text="Filing: Revenue rose 7.2% YoY.",
    )
    c_bad = ClaimItem(
        id="clm-bad",
        type="fact",
        text="Revenue rose 99.0% YoY.",
        evidence_ids=["ev-1"],
    )
    from app.citations.verifier import verify_claims

    ver = verify_claims([c_bad], [ev])
    ratio = ver.verified_claims / ver.total_claims
    assert ratio == 0.0
    assert ver.claims[0].status == "unverified"
