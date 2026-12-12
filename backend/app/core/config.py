"""Application settings.

All configuration comes from environment variables (or a `.env` file in the
project root). Nothing secret is hard-coded here. Secrets that later phases
need (Groq key, Google OAuth, encryption keys) are optional now and are checked
by the feature that uses them, so the app can start before they are set.
"""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# backend/app/core/config.py -> project root is three parents above `app`
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # General
    app_name: str = "Job Applier"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"
    # NoDecode: let our validator parse "a,b" instead of pydantic-settings' JSON parser.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    # Infrastructure
    database_url: str = "postgresql+psycopg://jobapplier:jobapplier@127.0.0.1:5432/jobapplier"
    redis_url: str = "redis://127.0.0.1:6379/0"
    storage_dir: Path = PROJECT_ROOT / "storage"

    # Secrets used by later phases (validated where they are used)
    jwt_secret: SecretStr | None = None
    token_encryption_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None  # optional paid provider

    # LLM selection. Default is free: Groq free tier with its strongest
    # reasoning model. The exact model list is re-checked in Phase 5.
    llm_provider: Literal["groq", "anthropic"] = "groq"
    llm_model: str = "openai/gpt-oss-120b"
    # Google OAuth + Gmail (Phase 8). The redirect URI must match the one registered
    # in Google Cloud exactly. After connecting, the browser goes back to frontend_url.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str = "http://localhost:8000/api/v1/integrations/google/callback"
    frontend_url: str = "http://localhost:5173"
    # Browser helper (Phase 9). It runs on your computer, outside Docker, so the
    # browser window is visible. From inside Docker use http://host.docker.internal:8765.
    browser_worker_url: str = "http://127.0.0.1:8765"
    browser_worker_token: SecretStr | None = None
    # Phase 13: per-user limits on login, AI calls, sends and uploads (Redis).
    rate_limit_enabled: bool = True

    @field_validator("log_level")
    @classmethod
    def _upper_log_level(cls, v: str) -> str:
        v = v.upper()
        if v not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"invalid log level: {v}")
        return v

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        # Allow CORS_ORIGINS="http://a,http://b" as well as a JSON list.
        if isinstance(v, str) and not v.strip().startswith("["):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
