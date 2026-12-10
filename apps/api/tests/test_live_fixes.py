from fastapi.testclient import TestClient

from app.agents.debate import DebateOrchestrator, debate_store
from app.agents.explainer import ExplainerAgent, numbers_preserved
from app.cache import app_cache
from app.config.settings import Settings, get_settings
from app.main import app


def test_local_dev_demo_token_only_accepted_when_unconfigured_dev():
    # In development with empty Supabase config -> demo token works
    app.dependency_overrides[get_settings] = lambda: Settings(
        app_env="development",
        supabase_jwt_secret="",
        supabase_url="",
    )
    try:
        client = TestClient(app)
        ok = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer mock-jwt-demo-user-aarav"})
        assert ok.status_code == 200
        assert ok.json()["id"] == "demo-user-aarav"
    finally:
        app.dependency_overrides.clear()

    # In production -> demo token rejected with 401
    app.dependency_overrides[get_settings] = lambda: Settings(
        app_env="production",
        supabase_jwt_secret="",
        supabase_url="",
    )
    try:
        client = TestClient(app)
        denied = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer mock-jwt-demo-user-aarav"})
        assert denied.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_explainer_translates_hindi_and_malayalam_with_number_preservation(monkeypatch):
    app_cache.clear()
    monkeypatch.setattr(
        "app.agents.explainer._translate_via_web",
        lambda text, lang: (
            "RELIANCE.NS का राजस्व 7.2% बढ़ा।" if lang == "hi" else "RELIANCE.NS വരുമാനം 7.2% വർദ്ധിച്ചു."
        ),
    )
    agent = ExplainerAgent(settings=Settings(openai_api_key_1=""))
    src = "RELIANCE.NS revenue grew 7.2% YoY."

    hi = agent.explain(text=src, language="hi")
    assert "RELIANCE.NS" in hi.explained_text
    assert "7.2%" in hi.explained_text
    assert numbers_preserved(src, hi.explained_text)
    assert any(ord(ch) > 127 for ch in hi.explained_text)

    ml = agent.explain(text=src, language="ml")
    assert "RELIANCE.NS" in ml.explained_text
    assert "7.2%" in ml.explained_text
    assert numbers_preserved(src, ml.explained_text)


def test_debate_populates_platforms_checked_and_evidence(monkeypatch):
    monkeypatch.setattr(
        "app.agents.research._fetch_yfinance_fundamentals",
        lambda _t: {"summary": "Infosys provides global IT consulting and digital services.", "revenue_growth": 0.08},
    )
    monkeypatch.setattr(
        "app.agents.web_crosscheck.cross_check_web_sources",
        lambda query, **kwargs: [
            {
                "title": "Infosys wins cloud deal",
                "url": "https://www.livemint.com/companies",
                "article_url": "https://www.livemint.com/companies/infy",
                "content": "Infosys expanded its European cloud pipeline by 8%.",
                "platform": "Google News",
                "publisher": "Mint",
            }
        ],
    )
    cfg = Settings(openai_api_key_1="", tavily_api_key_1="")
    rec = debate_store.create(user_id="u-deb-xcheck", ticker="INFY.NS", mode="thesis")
    orch = DebateOrchestrator(settings=cfg)
    completed = orch.run_debate(rec.id, user_id="u-deb-xcheck")
    assert len(completed.platforms_checked) >= 2
    assert len(completed.evidence) >= 1
    assert any("Google News" in p or "Bing News" in p for p in completed.platforms_checked)
