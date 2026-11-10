"""Provider-independent model interface (ADR 0005).

Adapters only translate requests and responses. Rate limiting, retries,
budgets and ModelCall records live in services (model_gateway.py), so every
provider and the test fake get identical behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ChatRequest:
    messages: list[dict[str, str]]
    schema_name: str
    json_schema: dict[str, Any]
    temperature: float
    max_output_tokens: int


@dataclass(frozen=True)
class ChatResult:
    content: str
    input_tokens: int | None  # as reported by the provider; None if not reported
    output_tokens: int | None
    provider_model: str | None = None
    finish_reason: str | None = None


@dataclass(frozen=True)
class OcrPage:
    index: int  # 0-based page index
    text: str


@dataclass(frozen=True)
class OcrResult:
    pages: list[OcrPage]
    pages_processed: int | None = None
    provider_model: str | None = None


class ModelError(Exception):
    """Base for provider errors. `code` is a short, content-free error code."""

    code = "provider_error"

    def __init__(self, message: str = "", *, retry_after: float | None = None) -> None:
        super().__init__(message or self.code)
        self.retry_after = retry_after


class RateLimitedError(ModelError):
    code = "rate_limited"


class QuotaExceededError(ModelError):
    code = "provider_quota"


class AuthError(ModelError):
    code = "provider_auth"


class ProviderTimeoutError(ModelError):
    code = "timeout"


class ServerError(ModelError):
    code = "server_error"


class BadRequestError(ModelError):
    code = "bad_request"


class InvalidResponseError(ModelError):
    code = "invalid_response"


class ModelAdapter(Protocol):
    provider: str
    model_id: str
    ocr_model_id: str | None

    def chat_json(self, request: ChatRequest) -> ChatResult: ...

    def ocr(self, content: bytes, media_type: str, pages: list[int] | None) -> OcrResult: ...


@dataclass
class RecordedCall:
    kind: str  # "chat" | "ocr"
    request: ChatRequest | None = None
    media_type: str | None = None
    pages: list[int] | None = field(default=None)
