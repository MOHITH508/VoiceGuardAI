"""Application configuration using Pydantic Settings."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "VoiceGuard AI"
    app_version: str = "1.0.0"
    environment: str = "development"
    log_level: str = "INFO"

    database_url: str = "sqlite:///./voiceguard_local.db"

    api_v1_prefix: str = "/api/v1"
    admin_api_key: str = "voiceguard-dev-admin-key-change-in-prod"
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://localhost:3000",
            "http://127.0.0.1:5173",
        ]
    )

    max_payload_bytes: int = 1_048_576
    max_transcript_messages: int = 1000
    max_batch_size: int = 200

    # LLM settings (completely optional; core pipeline runs offline)
    llm_provider: str = "none"  # none | mock | openai_compatible
    llm_model_name: str = "offline-deterministic-mock"
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_timeout_seconds: float = 5.0
    llm_max_retries: int = 1

    active_policy_version: str = "1.0.0"
    evaluator_version: str = "1.0.0"
    metrics_enabled: bool = True

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                return json.loads(stripped)
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
