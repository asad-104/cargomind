"""Application settings, read from the environment (and `.env`) only.

The API key is optional in Phase 2, typed as SecretStr, and never logged or
shown in repr.
"""

from __future__ import annotations

import re
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_DATED = re.compile(r"\d{4}")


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

    # --- Model provider (ADR 0005). Unset model/key → jobs pause "model_unconfigured". ---
    model_provider: Literal["mistral"] = "mistral"
    #: Family label recorded on every field, e.g. "mistral-small".
    model_name: str = ""
    #: Pinned dated model ID sent to the API, e.g. "mistral-small-2506" (never "-latest").
    model_version: str = ""
    model_base_url: str = "https://api.mistral.ai"
    mistral_api_key: SecretStr | None = None
    model_timeout_seconds: float = Field(default=60.0, gt=0)
    model_temperature: float = Field(default=0.0, ge=0)
    model_max_output_tokens: int = Field(default=2048, gt=0)
    model_rate_limit_rps: float = Field(default=1.0, gt=0)
    model_monthly_token_budget: int = Field(default=20_000_000, ge=0)
    #: OCR model (ADR 0007, Proposed): label and pinned dated ID.
    ocr_model_name: str = ""
    ocr_model_version: str = ""

    # --- Retry and backoff (ADR 0006) ---
    model_max_rate_limit_retries: int = Field(default=5, ge=0)
    model_backoff_base_seconds: float = Field(default=1.0, gt=0)
    model_backoff_cap_seconds: float = Field(default=60.0, gt=0)

    # --- Budgets (ADR 0014) ---
    budget_classification_calls_per_document: int = Field(default=1, ge=0)
    budget_attempts_per_page: int = Field(default=3, ge=1)
    budget_hard_cap_per_document: int = Field(default=40, ge=1)

    # --- Pipeline tolerances (ADR 0010, 0011) and text layer ---
    validation_line_tolerance: Decimal = Decimal("0.01")
    validation_total_tolerance_per_line: Decimal = Decimal("0.01")
    reconciliation_weight_relative_tolerance: Decimal = Decimal("0.005")
    min_text_layer_chars: int = Field(default=20, ge=0)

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

    @field_validator("model_name", "model_version", "ocr_model_name", "ocr_model_version")
    @classmethod
    def _no_latest_alias(cls, value: str) -> str:
        if "latest" in value.strip().lower():
            raise ValueError("model name/version must be a pinned dated version, never '-latest'")
        return value.strip()

    @field_validator("model_version", "ocr_model_version")
    @classmethod
    def _dated_version(cls, value: str) -> str:
        if value and not _DATED.search(value):
            raise ValueError(
                "model version must be a pinned dated ID containing a 4-digit date part, "
                "e.g. 'mistral-small-2506'"
            )
        return value

    @property
    def model_configured(self) -> bool:
        key = self.mistral_api_key.get_secret_value() if self.mistral_api_key else ""
        return bool(key and self.model_name and self.model_version)

    @property
    def ocr_configured(self) -> bool:
        return self.model_configured and bool(self.ocr_model_name and self.ocr_model_version)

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
