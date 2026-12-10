import time

import httpx
import jwt
from fastapi.testclient import TestClient

from app.agents.explainer import ExplainerAgent, numbers_preserved
from app.agents.stress_parser import parse_stress_scenario
from app.config.settings import Settings, get_settings
from app.llm.client import OpenAIClient
from app.main import app
from app.risk.engine import parse_nl_stress_scenario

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


def _auth_headers(sub: str = "user-explain-test") -> dict:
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


def test_nl_stress_parser_and_risk_hook():
    s1 = parse_stress_scenario("RBI hikes repo rate by 50 bps", settings=_override_settings())
    assert s1 == {"type": "rate_hike", "params": {"bps": 50.0}}

    s2 = parse_nl_stress_scenario("IT sector falls 15%")
    assert s2.type == "sector"
    assert s2.params["sector"] == "IT"
    assert s2.params["shock_pct"] == -15.0

    s3 = parse_nl_stress_scenario("Replay covid 2020 crash")
    assert s3.type == "replay"
    assert s3.params["scenario"] == "covid_2020"


def test_explainer_preserves_numbers_and_rejects_llm_number_drift():
    assert numbers_preserved("Revenue grew 7.2% to Rs 2,40,000 crore.", "Sales rose 7.2% reaching Rs 240000 cr.") is True
    assert numbers_preserved("Revenue grew 7.2% YoY.", "Revenue grew 11.5% YoY.") is False

    # Mock LLM that drifts 7.2% -> 9.9%: ExplainerAgent must reject & keep 7.2%
    def bad_num_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Revenue grew 9.9% YoY."}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            },
        )

    client = OpenAIClient(
        settings=Settings(_env_file=None, openai_api_key_1="mock-openai-k1", openai_model_fast="gpt-4o-mini"),
        transport=httpx.MockTransport(bad_num_handler),
    )
    agent = ExplainerAgent(settings=Settings(_env_file=None, openai_api_key_1="mock-openai-k1"), llm_client=client)
    res = agent.explain(text="Consolidated EBITDA margin stood at 7.2% YoY.", language="hi")
    assert "7.2%" in res.explained_text
    assert "9.9%" not in res.explained_text


def test_explain_and_glossary_endpoints_en_hi_ml():
    app.dependency_overrides[get_settings] = _override_settings
    try:
        client = TestClient(app)
        headers = _auth_headers()

        for lang in ("en", "hi", "ml"):
            resp = client.post(
                "/api/v1/explain",
                headers=headers,
                json={
                    "text": "Consolidated EBITDA grew 7.2% YoY with beta 0.94.",
                    "language": lang,
                    "level": "new",
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["language"] == lang
            assert "7.2%" in body["explained_text"]
            assert "0.94" in body["explained_text"]
            assert body["preserved_numbers"] == ["7.2%", "0.94"]

        g_hi = client.get("/api/v1/glossary/Drawdown?lang=hi", headers=headers)
        assert g_hi.status_code == 200
        assert g_hi.json()["lang"] == "hi"
        assert len(g_hi.json()["definition"]) > 10

        g_ml = client.get("/api/v1/glossary/Beta?lang=ml", headers=headers)
        assert g_ml.status_code == 200
        assert g_ml.json()["lang"] == "ml"

        batch_resp = client.post(
            "/api/v1/explain/batch",
            headers=headers,
            json={
                "texts": [
                    "Consolidated EBITDA grew 7.2% over the 20-day window.",
                    "Portfolio drawdown stays below 4.5% threshold.",
                ],
                "language": "hi",
            },
        )
        assert batch_resp.status_code == 200
        batch_body = batch_resp.json()
        assert batch_body["language"] == "hi"
        assert len(batch_body["translations"]) == 2
        assert "7.2%" in batch_body["translations"][0]
        assert "4.5%" in batch_body["translations"][1]
    finally:
        app.dependency_overrides.clear()


def test_numbers_preserved_handles_hyphenated_numbers():
    assert numbers_preserved("20-day volatility rose 5.2%.", "20 दिन की अस्थिरता 5.2% बढ़ी।") is True
    assert numbers_preserved("20-day volatility rose 5.2%.", "25 दिन की अस्थिरता 5.2% बढ़ी।") is False
