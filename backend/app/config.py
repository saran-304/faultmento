"""Application settings. Reads .env from the repo root, then backend/.env.

Secrets (API keys) are never logged or returned by any endpoint.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    groq_fallback_model: str = "openai/gpt-oss-120b"
    groq_timeout_seconds: float = 30.0

    hindsight_base_url: str = "http://localhost:8888"
    hindsight_api_key: str = ""
    hindsight_bank_id: str = "faultmemento-lab"
    hindsight_timeout_seconds: float = 30.0

    database_url: str = "sqlite:///./faultmemento.db"
    frontend_origin: str = "http://localhost:5173"

    @property
    def groq_configured(self) -> bool:
        return bool(self.groq_api_key.strip())

    @property
    def hindsight_configured(self) -> bool:
        return bool(self.hindsight_base_url.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
