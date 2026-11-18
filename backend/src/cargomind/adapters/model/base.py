"""Provider-independent model interface (ADR 0005).

Adapters only translate requests and responses. Rate limiting, retries,
budgets and ModelCall records live in services (model_gateway.py), so every
provider and the test fake get identical behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ImagePart:
    """One page image sent with an extraction request (page-scoped, ADR 0026)."""

    mime_type: str
    data: bytes
    #: Pixel size, used for the TPM reservation (documented tile rule).
    width: int | None = None
    height: int | None = None


@dataclass(frozen=True)
class ChatRequest:
    messages: list[dict[str, str]]
    schema_name: str
    json_schema: dict[str, Any]
    temperature: float
    max_output_tokens: int
    images: tuple[ImagePart, ...] = ()
    #: Model to call; the gateway sets it (primary, fallback or a fixed evaluation model).
    model_id: str | None = None


@dataclass(frozen=True)
class ChatResult:
    content: str
    input_tokens: int | None  # as reported by the provider; None if not reported
    output_tokens: int | None
    #: API-returned model version (Gemini `modelVersion`), if reported.
    provider_model: str | None = None
    finish_reason: str | None = None
    thought_tokens: int | None = None
    #: Model ID the gateway called (set by the gateway, recorded on every field).
    model_id: str | None = None
    cache_hit: bool = False
    #: The ModelCall row recorded for this result (set by the gateway).
    model_call_id: str | None = None


#: Failure reason for a response cut off at the output-token limit (a1, dev pass 2).
OUTPUT_TRUNCATED = "output_truncated"
#: Finish reasons meaning the output hit the token limit (Gemini MAX_TOKENS; the dormant
#: Mistral adapter reports "length"). Such output is incomplete by definition.
TRUNCATED_FINISH_REASONS = frozenset({"MAX_TOKENS", "length"})


def is_truncated(result: ChatResult) -> bool:
    """True if the provider stopped because of the output-token limit. The answer is never
    accepted (an allowlisted repair could close truncated JSON and hide lost items), and it
    is not retried with the same settings: at temperature 0 a retry repeats the cut."""
    return result.finish_reason in TRUNCATED_FINISH_REASONS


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

    def __init__(
        self, message: str = "", *, retry_after: float | None = None, http_status: int | None = None
    ) -> None:
        super().__init__(message or self.code)
        self.retry_after = retry_after
        #: HTTP status of the provider response, if there was one (None for transport errors).
        self.http_status = http_status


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


class DailyQuotaExceededError(ModelError):
    """Provider daily quota exhausted (Gemini 429 quota_exceeded / per-day quota)."""

    code = "daily_quota_exhausted"


class SafetyBlockedError(ModelError):
    """The provider blocked the prompt or the response (safety, recitation, prohibited)."""

    code = "safety_blocked"


class VerificationRequiredError(ModelError):
    """FREE_TIER_VERIFICATION_REQUIRED: the project must be verified before free use."""

    code = "free_tier_verification_required"


class BillingRequiredError(ModelError):
    """Payment or billing required. Never resolved by enabling a paid tier."""

    code = "billing_required"


class ModelAdapter(Protocol):
    provider: str
    #: Default model ID when a request does not name one.
    model_id: str
    #: Dormant Mistral OCR model; None for providers without an OCR endpoint (Gemini).
    ocr_model_id: str | None

    def chat_json(self, request: ChatRequest) -> ChatResult: ...

    def ocr(self, content: bytes, media_type: str, pages: list[int] | None) -> OcrResult: ...


@dataclass
class RecordedCall:
    kind: str  # "chat" | "ocr"
    request: ChatRequest | None = None
    media_type: str | None = None
    pages: list[int] | None = field(default=None)
