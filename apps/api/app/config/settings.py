from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]
ROOT_ENV_PATH = REPO_ROOT / ".env"


class Settings(BaseSettings):
    """Application configuration loaded from environment variables and root .env."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_ENV_PATH) if ROOT_ENV_PATH.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "SignalDesk"
    app_version: str = "0.1.0"
    app_env: str = "development"
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173,https://signaldesk-proto.netlify.app"
    cron_secret: str = ""

    # Supabase
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""
    database_url: str = ""

    # External API pools (Tavily used by M2 for /market/news)
    tavily_api_key_1: str = ""
    tavily_api_key_2: str = ""
    tavily_api_key_3: str = ""

    # OpenAI (M3)
    openai_api_key_1: str = ""
    openai_api_key_2: str = ""
    openai_api_key_3: str = ""
    openai_model_fast: str = "gpt-4o-mini"
    openai_model_strong: str = "gpt-4o"

    # Context.dev (M3)
    context_dev_api_key_1: str = ""
    context_dev_api_key_2: str = ""
    context_dev_api_key_3: str = ""

    # Operational limits
    rate_limit_per_min: int = Field(default=60, ge=1)
    llm_max_output_tokens: int = Field(default=1200, ge=64)
    upload_max_bytes: int = Field(default=2_097_152, ge=1024)

    @property
    def cors_origins(self) -> List[str]:
        origins = [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]
        return origins or [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "https://signaldesk-proto.netlify.app",
        ]

    @property
    def tavily_keys(self) -> List[str]:
        return [
            k.strip()
            for k in (self.tavily_api_key_1, self.tavily_api_key_2, self.tavily_api_key_3)
            if k and k.strip()
        ]

    @property
    def openai_keys(self) -> List[str]:
        return [
            k.strip()
            for k in (self.openai_api_key_1, self.openai_api_key_2, self.openai_api_key_3)
            if k and k.strip()
        ]

    @property
    def context_dev_keys(self) -> List[str]:
        return [
            k.strip()
            for k in (
                self.context_dev_api_key_1,
                self.context_dev_api_key_2,
                self.context_dev_api_key_3,
            )
            if k and k.strip()
        ]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
