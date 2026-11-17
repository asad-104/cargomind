"""Gemini API adapter over REST/httpx (ADR 0026): `generateContent`, stateless.

Request and response shapes follow Google's public docs, accessed 2026-11-16
(aistudio.google.com/api-reference/generate-content, /docs/structured-output,
/docs/thinking, /docs/image-understanding, /docs/api-errors, /docs/rate-limits).
They are UNVERIFIED UNTIL THE FIRST APPROVED LIVE CALL (Phase 3c, Step 3).

Verified in docs: endpoint `POST /v1beta/models/{model}:generateContent`; header
`x-goog-api-key`; `generationConfig.{temperature, maxOutputTokens,
responseMimeType, responseJsonSchema, thinkingConfig{thinkingLevel|thinkingBudget}}`;
`inlineData{mimeType, data}`; `candidates[].content.parts[].text`,
`candidates[].finishReason`, `promptFeedback.blockReason`,
`usageMetadata.{promptTokenCount, candidatesTokenCount, thoughtsTokenCount}`,
`modelVersion`; `GET /v1beta/models`.
Not found in docs (assumed): the `systemInstruction` request field name for
generateContent; the exact error-body format (both the snake_case and the classic
numeric-code formats are handled); `Retry-After` / `RetryInfo`; models-list paging.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable
from typing import Any

import httpx

from cargomind.adapters.model.base import (
    AuthError,
    BadRequestError,
    BillingRequiredError,
    ChatRequest,
    ChatResult,
    DailyQuotaExceededError,
    InvalidResponseError,
    ModelError,
    OcrResult,
    ProviderTimeoutError,
    RateLimitedError,
    SafetyBlockedError,
    ServerError,
    VerificationRequiredError,
)
from cargomind.adapters.model.schema_compat import to_gemini_schema

#: Partially verified in the live feasibility test of 2026-11-16 (docs/evaluation/
#: feasibility-2026-11-16.md): endpoint, header, systemInstruction, responseJsonSchema,
#: thinkingLevel, inlineData, usage counts, modelVersion (echoes the model ID) and the
#: classic error body (400/500/503) are verified. thinkingBudget 0 is rejected by
#: gemini-3.5-flash-lite. Still unverified: 429 bodies, Retry-After/RetryInfo, safety
#: finish reasons, verification/billing errors.
SHAPES_VERIFIED = False

#: finishReason values meaning the response was blocked rather than completed.
BLOCKING_FINISH_REASONS = frozenset(
    {
        "SAFETY",
        "RECITATION",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "SPII",
        "IMAGE_SAFETY",
        "IMAGE_PROHIBITED_CONTENT",
        "IMAGE_RECITATION",
    }
)
_MOVING = re.compile(r"(^|[-_.:/])(latest|preview|exp|experimental)($|[-_.:/0-9])", re.I)
_DURATION = re.compile(r"^(\d+(?:\.\d+)?)s$")


def thinking_config(spec: str) -> dict[str, Any] | None:
    """'omit' → no thinkingConfig; 'budget:N' → thinkingBudget; otherwise thinkingLevel."""
    if spec == "omit":
        return None
    if spec.startswith("budget:"):
        return {"thinkingBudget": int(spec.split(":", 1)[1])}
    return {"thinkingLevel": spec}


def check_model_id(model_id: str) -> str:
    model_id = model_id.removeprefix("models/").strip()
    if not model_id or _MOVING.search(model_id):
        raise ValueError("a stable model ID is required; latest/preview/exp aliases are rejected")
    return model_id


def _int_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) and value >= 0 else None


def _retry_after(response: httpx.Response, error: dict[str, Any]) -> float | None:
    header = response.headers.get("retry-after")
    if header is not None:
        try:
            return max(float(header), 0.0)
        except ValueError:
            pass
    for detail in error.get("details") or []:
        if isinstance(detail, dict) and isinstance(detail.get("retryDelay"), str):
            match = _DURATION.match(detail["retryDelay"])
            if match:
                return float(match.group(1))
    return None


def _is_daily(error: dict[str, Any]) -> bool:
    """Per-day quota (vs per-minute rate limit), from either documented body format."""
    if error.get("code") == "quota_exceeded":
        return True
    for detail in error.get("details") or []:
        if not isinstance(detail, dict):
            continue
        for violation in detail.get("violations") or []:
            if not isinstance(violation, dict):
                continue
            ids = f"{violation.get('quotaId', '')} {violation.get('quotaMetric', '')}".lower()
            if "perday" in ids or "per_day" in ids or "daily" in ids:
                return True
    message = str(error.get("message", "")).lower()
    return "per day" in message or "daily" in message


def raise_for_status(response: httpx.Response) -> None:
    """Map an error response. Never copies the body into the error message. The HTTP
    status is kept on the error (recorded on the model call)."""
    status = response.status_code
    if status < 400:
        return
    error = _mapped_error(response, status)
    error.http_status = status
    raise error


def _mapped_error(response: httpx.Response, status: int) -> ModelError:
    try:
        body = response.json()
    except (json.JSONDecodeError, ValueError):
        body = {}
    error = body.get("error") if isinstance(body, dict) else None
    error = error if isinstance(error, dict) else {}
    code = error.get("code")
    status_name = str(error.get("status", ""))
    label = f"HTTP {status} {code if isinstance(code, str) else status_name}".strip()
    scan = json.dumps(error).upper()
    if "FREE_TIER_VERIFICATION_REQUIRED" in scan:
        return VerificationRequiredError(label)
    if status == 402 or code == "payment_required":
        return BillingRequiredError(label)
    if status == 400 and (code == "failed_precondition" or status_name == "FAILED_PRECONDITION"):
        # Classic Gemini meaning: free tier unavailable for the project; billing needed.
        return BillingRequiredError(label)
    if status == 429:
        retry_after = _retry_after(response, error)
        if _is_daily(error):
            return DailyQuotaExceededError(label, retry_after=retry_after)
        return RateLimitedError(label, retry_after=retry_after)
    if status in (401, 403):
        return AuthError(label)
    if status in (408, 504):
        return ProviderTimeoutError(label)
    if status >= 500:
        return ServerError(label, retry_after=_retry_after(response, error))
    return BadRequestError(label)


class GeminiAdapter:
    provider = "gemini"
    ocr_model_id: str | None = None  # Gemini has no OCR endpoint (ADR 0026)

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model_id: str,
        timeout_seconds: float,
        thinking: Callable[[str], str] | str = "MINIMAL",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model_id = check_model_id(model_id)
        #: Per-model thinking spec: a function of the model ID, or one spec for all models.
        self.thinking = thinking
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"x-goog-api-key": api_key, "Accept": "application/json"},
            timeout=timeout_seconds,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        try:
            response = self._client.request(method, path, json=body)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("request timed out") from exc
        except httpx.HTTPError as exc:
            raise ServerError(f"transport error: {type(exc).__name__}") from exc
        raise_for_status(response)
        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise InvalidResponseError("response is not JSON") from exc
        if not isinstance(data, dict):
            raise InvalidResponseError("response is not a JSON object")
        return data

    def build_body(self, request: ChatRequest, model: str | None = None) -> dict[str, Any]:
        model = model or self.model_id
        system = "\n\n".join(m["content"] for m in request.messages if m["role"] == "system")
        parts: list[dict[str, Any]] = [
            {"text": m["content"]} for m in request.messages if m["role"] == "user"
        ]
        parts += [
            {
                "inlineData": {
                    "mimeType": img.mime_type,
                    "data": base64.b64encode(img.data).decode("ascii"),
                }
            }
            for img in request.images
        ]
        generation: dict[str, Any] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_output_tokens,
            "responseMimeType": "application/json",
            "responseJsonSchema": to_gemini_schema(request.json_schema),
        }
        spec = self.thinking(model) if callable(self.thinking) else self.thinking
        config = thinking_config(spec)
        if config is not None:
            generation["thinkingConfig"] = config
        body: dict[str, Any] = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": generation,
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return body

    def chat_json(self, request: ChatRequest) -> ChatResult:
        model = check_model_id(request.model_id or self.model_id)
        data = self._request(
            "POST", f"/v1beta/models/{model}:generateContent", self.build_body(request, model)
        )
        feedback = data.get("promptFeedback")
        if isinstance(feedback, dict) and feedback.get("blockReason"):
            raise SafetyBlockedError(f"prompt blocked: {feedback['blockReason']}")
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise InvalidResponseError("no candidates in response")
        candidate = candidates[0] if isinstance(candidates[0], dict) else {}
        finish = candidate.get("finishReason")
        if isinstance(finish, str) and finish in BLOCKING_FINISH_REASONS:
            raise SafetyBlockedError(f"response blocked: {finish}")
        content = candidate.get("content")
        parts = content.get("parts") if isinstance(content, dict) else None
        text = "".join(
            p["text"]
            for p in (parts or [])
            if isinstance(p, dict) and isinstance(p.get("text"), str) and not p.get("thought")
        )
        raw_usage = data.get("usageMetadata")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        version = data.get("modelVersion")
        return ChatResult(
            content=text,
            input_tokens=_int_or_none(usage.get("promptTokenCount")),
            output_tokens=_int_or_none(usage.get("candidatesTokenCount")),
            provider_model=version if isinstance(version, str) else None,
            finish_reason=finish if isinstance(finish, str) else None,
            thought_tokens=_int_or_none(usage.get("thoughtsTokenCount")),
            model_id=model,
        )

    def ocr(self, content: bytes, media_type: str, pages: list[int] | None) -> OcrResult:
        raise ModelError("Gemini has no OCR endpoint; pages use Tesseract or page images")

    #: Pages fetched and whether the list was complete, for the last list_models call.
    last_list_pages: int = 0
    last_list_complete: bool = False

    def list_models(self, max_pages: int = 20, page_size: int = 1000) -> list[dict[str, Any]]:
        """GET /v1beta/models with pageSize (API default 50, maximum 1000) and pageToken.
        At most `max_pages` requests; `last_list_complete` is False if pages remained."""
        models: list[dict[str, Any]] = []
        token: str | None = None
        self.last_list_pages, self.last_list_complete = 0, False
        for _ in range(max_pages):
            path = f"/v1beta/models?pageSize={page_size}" + (f"&pageToken={token}" if token else "")
            data = self._request("GET", path, None)
            self.last_list_pages += 1
            models += [m for m in data.get("models") or [] if isinstance(m, dict)]
            token = (
                data.get("nextPageToken") if isinstance(data.get("nextPageToken"), str) else None
            )
            if not token:
                self.last_list_complete = True
                break
        return models
