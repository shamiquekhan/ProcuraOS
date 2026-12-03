"""Application configuration.

Settings come from the environment only. No secret has a usable default:
the app refuses to start with the placeholder secret when ``ENVIRONMENT``
is anything other than ``dev``.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_SECRET = "dev-only-insecure-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PROCURAOS_",
        env_file=".env",
        extra="ignore",
    )

    environment: Literal["dev", "test", "staging", "prod"] = "dev"
    allow_registration: bool = False

    # Database. SQLite is supported for tests and local development only.
    database_url: str = "sqlite+pysqlite:///./procuraos.db"
    sql_echo: bool = False

    # Auth (HS256 bearer tokens). Replace with an OIDC provider in production.
    secret_key: str = PLACEHOLDER_SECRET
    access_token_ttl_seconds: int = 60 * 60 * 8

    # Object storage
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_root: str = "./storage"
    storage_s3_bucket: str | None = None

    # Upload guard rails
    max_upload_bytes: int = 20 * 1024 * 1024
    max_pdf_pages: int = 200

    # Browser origin allowed to call the API
    cors_origins: str = "http://localhost:3000"

    # Ledger
    base_currency: str = "USD"

    # Optional LLM/Ocr providers. Absent means deterministic-only mode.
    llm_provider: Literal["none", "ollama", "openai"] = "none"
    llm_model: str = ""
    llm_base_url: str = "http://localhost:11434"

    log_level: str = "INFO"

    @field_validator("secret_key")
    @classmethod
    def _reject_placeholder_outside_dev(cls, v: str, info) -> str:
        env = info.data.get("environment", "dev")
        if env not in ("dev", "test") and v == PLACEHOLDER_SECRET:
            raise ValueError(
                "PROCURAOS_SECRET_KEY must be set to a real secret outside dev/test"
            )
        if env not in ("dev", "test") and len(v) < 32:
            raise ValueError("PROCURAOS_SECRET_KEY must be at least 32 characters")
        return v

    @field_validator("database_url")
    @classmethod
    def _require_postgres_outside_dev(cls, v: str, info) -> str:
        env = info.data.get("environment", "dev")
        if env == "prod" and v.startswith("sqlite"):
            raise ValueError("SQLite is not permitted in production")
        return v

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
