from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_endpoints():
    for path in ("/health", "/api/v1/health"):
        resp = client.get(path, headers={"X-Request-ID": "req-test-123"})
        assert resp.status_code == 200
        assert resp.headers.get("X-Request-ID") == "req-test-123"
        data = resp.json()
        assert data["status"] == "ok"
        assert "version" in data
        assert "timestamp" in data


def test_cors_allow_list():
    for origin in ("http://localhost:5173", "https://signaldesk-proto.netlify.app"):
        resp = client.options(
            "/api/v1/market/status",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == origin


def test_standard_error_envelope_on_validation_error():
    resp = client.get("/api/v1/market/history/RELIANCE.NS?range=invalid_range")
    assert resp.status_code == 422
    body = resp.json()
    assert "error" in body
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert isinstance(body["error"]["request_id"], str) and len(body["error"]["request_id"]) > 0
