"""Application settings, read from the environment (and `.env`) only.

API keys are optional (jobs pause until configured), typed as SecretStr, and
never logged or shown in repr.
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
#: Moving aliases are never allowed as model IDs (CLAUDE.md "Model IDs").
_MOVING = re.compile(r"(^|[-_.:/])(latest|preview|exp|experimental)($|[-_.:/0-9])", re.IGNORECASE)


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
    #: Shared usage ledger (ADR 0041), written by the app and every evaluation run. Unset:
    #: `<data_dir>/usage-ledger.db`. Evaluation workspaces pass the base value explicitly,
    #: so their own data directories never split the ledger.
    usage_ledger_path: Path | None = None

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

    # --- AI provider (ADR 0026). Unconfigured → jobs pause "model_unconfigured". ---
    ai_provider: Literal["gemini", "mistral"] = "gemini"
    gemini_api_key: SecretStr | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    #: Stable model IDs (never latest/preview/exp). Confirmed live with GET /v1beta/models.
    gemini_primary_model: str = ""
    gemini_fallback_model: str = ""
    gemini_second_arm_model: str = ""
    #: API-returned modelVersion verified live per model; a different value pauses the job
    #: with model_version_changed (CLAUDE.md, ADR 0026). MODEL_VERIFIED_VERSION in CLAUDE.md.
    gemini_primary_verified_version: str = ""
    gemini_fallback_verified_version: str = ""
    gemini_second_arm_verified_version: str = ""
    #: Dated `version` from GET /v1beta/models, verified live (e.g. "3.5-flash-lite-07-2026").
    #: Compared at app and evaluation start; a difference pauses with model_version_changed.
    gemini_primary_listed_version: str = ""
    gemini_fallback_listed_version: str = ""
    gemini_second_arm_listed_version: str = ""
    #: thinkingConfig per model: "MINIMAL" | "LOW" | "MEDIUM" | "HIGH" | "budget:<n>" | "omit".
    gemini_primary_thinking: str = "MINIMAL"
    gemini_fallback_thinking: str = "MINIMAL"
    #: Gemma support for thinkingConfig is not documented; omitted until verified live.
    gemini_second_arm_thinking: str = "omit"
    #: Free-tier limits from the AI Studio console, 2026-11-13 (per model, per project).
    gemini_primary_rpm: int = Field(default=15, gt=0)
    gemini_primary_tpm: int = Field(default=250_000, gt=0)
    gemini_primary_rpd: int = Field(default=500, gt=0)
    gemini_fallback_rpm: int = Field(default=15, gt=0)
    gemini_fallback_tpm: int = Field(default=250_000, gt=0)
    gemini_fallback_rpd: int = Field(default=500, gt=0)
    gemini_second_arm_rpm: int = Field(default=30, gt=0)
    gemini_second_arm_tpm: int = Field(default=16_000, gt=0)
    gemini_second_arm_rpd: int = Field(default=14_400, gt=0)

    # --- Shared model settings ---
    model_timeout_seconds: float = Field(default=120.0, gt=0)
    model_temperature: float = Field(default=0.0, ge=0)
    model_max_output_tokens: int = Field(default=8192, gt=0)
    #: Overall pacing floor across models (requests per second), on top of per-model RPM.
    model_rate_limit_rps: float = Field(default=1.0, gt=0)
    #: Overall monthly guard across all models (provider-reported tokens).
    model_monthly_token_budget: int = Field(default=20_000_000, ge=0)

    # --- Pages without a text layer (ADR 0026) ---
    # Circuit breaker on provider 5xx (per model): pause after more than threshold of the
    # last `window` requests ended in 5xx; one probe after each cooldown.
    model_breaker_window: int = Field(default=10, ge=1)
    model_breaker_threshold: float = Field(default=0.5, gt=0, lt=1)
    model_breaker_cooldown_seconds: float = Field(default=600.0, gt=0)
    #: Pause after a request's 5xx/timeout retries run out while the breaker stays closed
    #: (B2, dev pass 1): the job resumes after this delay instead of failing the page.
    model_unavailable_retry_seconds: float = Field(default=60.0, gt=0)
    page_image_route: Literal["tesseract", "image"] = "image"  # ADR 0027
    render_dpi: int = Field(default=150, ge=72, le=400)
    #: Cap on a rendered page image (separate from the upload pixel limit).
    render_max_pixels: int = Field(default=25_000_000, gt=0)
    tesseract_command: str = "tesseract"
    tesseract_language: str = "eng"
    tesseract_timeout_seconds: float = Field(default=60.0, gt=0)
    tesseract_memory_mb: int = Field(default=512, gt=0)

    # --- Dormant Mistral adapter (unverified; ADR 0005 superseded) ---
    model_name: str = ""
    model_version: str = ""
    model_base_url: str = "https://api.mistral.ai"
    mistral_api_key: SecretStr | None = None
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

    @field_validator(
        "gemini_primary_model",
        "gemini_fallback_model",
        "gemini_second_arm_model",
        "gemini_primary_verified_version",
        "gemini_fallback_verified_version",
        "gemini_second_arm_verified_version",
        "gemini_primary_listed_version",
        "gemini_fallback_listed_version",
        "gemini_second_arm_listed_version",
    )
    @classmethod
    def _stable_model_id(cls, value: str) -> str:
        value = value.strip()
        if value and _MOVING.search(value):
            raise ValueError(
                "use the provider's stable model ID; IDs containing latest, preview, exp or "
                "other moving aliases are not allowed"
            )
        return value

    @field_validator(
        "gemini_primary_thinking", "gemini_fallback_thinking", "gemini_second_arm_thinking"
    )
    @classmethod
    def _thinking_spec(cls, value: str) -> str:
        value = value.strip()
        if value.upper() in {"MINIMAL", "LOW", "MEDIUM", "HIGH"}:
            return value.upper()
        if value.lower() == "omit" or re.fullmatch(r"budget:\d+", value):
            return value.lower()
        raise ValueError('thinking must be MINIMAL, LOW, MEDIUM, HIGH, "budget:<n>" or "omit"')

    def thinking_for(self, model_id: str) -> str:
        if model_id and model_id == self.gemini_fallback_model:
            return self.gemini_fallback_thinking
        if model_id and model_id == self.gemini_second_arm_model:
            return self.gemini_second_arm_thinking
        return self.gemini_primary_thinking

    @property
    def model_configured(self) -> bool:
        if self.ai_provider == "gemini":
            key = self.gemini_api_key.get_secret_value() if self.gemini_api_key else ""
            return bool(
                key
                and self.gemini_primary_model
                and self.gemini_primary_verified_version
                and self.gemini_primary_listed_version
            )
        key = self.mistral_api_key.get_secret_value() if self.mistral_api_key else ""
        return bool(key and self.model_name and self.model_version)

    @property
    def ocr_configured(self) -> bool:
        """Dormant Mistral OCR only; Gemini pages use Tesseract or page images."""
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

    @property
    def ledger_path(self) -> Path:
        return self.usage_ledger_path or self.data_dir / "usage-ledger.db"

    def secret_values(self) -> list[str]:
        """Secret strings that must never appear in logs or responses."""
        secrets: list[str] = []
        for key in (self.gemini_api_key, self.mistral_api_key):
            if key is not None and key.get_secret_value():
                secrets.append(key.get_secret_value())
        return secrets


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
