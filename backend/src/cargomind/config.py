"""Application settings, read from the environment (and `.env`) only.

The API key is optional in Phase 2, typed as SecretStr, and never logged or
shown in repr.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        protected_namespaces=(),
    )

    # --- App ---
    app_env: Literal["dev", "test", "prod"] = "dev"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)

    # --- API protection ---
    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    api_rate_limit_per_min: int = Field(default=300, gt=0)
    api_upload_rate_limit_per_min: int = Field(default=30, gt=0)

    # --- Storage ---
    data_dir: Path = Path("data")
    database_url: str = "sqlite:///data/cargomind.db"

    # --- Upload limits (ADR 0016; configurable defaults) ---
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    max_pdf_pages: int = Field(default=50, gt=0)
    max_image_pixels: int = Field(default=50_000_000, gt=0)
    pdf_parse_timeout_seconds: float = Field(default=30.0, gt=0)
    pdf_parse_memory_mb: int = Field(default=512, gt=0)
    pdf_decompression_limit_bytes: int = Field(default=200 * 1024 * 1024, gt=0)

    # --- Worker ---
    worker_enabled: bool = True
    worker_poll_seconds: float = Field(default=1.0, gt=0)

    # --- Model provider (used from Phase 3; optional now) ---
    model_provider: Literal["mistral"] = "mistral"
    model_name: str = ""
    model_version: str = ""
    model_base_url: str = "https://api.mistral.ai"
    mistral_api_key: SecretStr | None = None
    model_timeout_seconds: float = Field(default=60.0, gt=0)
    model_temperature: float = Field(default=0.0, ge=0)
    model_max_output_tokens: int = Field(default=2048, gt=0)
    model_rate_limit_rps: float = Field(default=1.0, gt=0)
    model_monthly_token_budget: int = Field(default=20_000_000, ge=0)

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("cors_allowed_origins")
    @classmethod
    def _no_wildcard(cls, value: list[str]) -> list[str]:
        for origin in value:
            if "*" in origin:
                raise ValueError(
                    "CORS_ALLOWED_ORIGINS must be an explicit list; '*' is not allowed"
                )
            if not origin.startswith(("http://", "https://")):
                raise ValueError(f"CORS origin must start with http:// or https://: {origin!r}")
        return value

    @field_validator("model_name", "model_version")
    @classmethod
    def _no_latest_alias(cls, value: str) -> str:
        if value.strip().lower().endswith("-latest") or value.strip().lower() == "latest":
            raise ValueError("model name/version must be a pinned dated version, never '-latest'")
        return value.strip()

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    def secret_values(self) -> list[str]:
        """Secret strings that must never appear in logs or responses."""
        secrets: list[str] = []
        if self.mistral_api_key is not None:
            raw = self.mistral_api_key.get_secret_value()
            if raw:
                secrets.append(raw)
        return secrets


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
