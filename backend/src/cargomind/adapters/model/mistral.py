"""Mistral API adapter over httpx (ADR 0005, Proposed).

Request/response shapes are implemented per the public docs accessed 2026-11-11
(URLs in ADR 0005) and are UNVERIFIED UNTIL THE FIRST LIVE CALL (Phase 3c):

- POST {base}/v1/chat/completions — per docs: body fields `model`, `messages`,
  `temperature`, `max_tokens`, `response_format`; `{"type": "json_schema"}`
  enables JSON-schema mode; response has `model`, `choices`, `usage`.
  NOT shown in the docs we could access (assumed, OpenAI-compatible shape):
  `response_format.json_schema` = {name, schema, strict}; `choices[0].message.content`;
  `usage.prompt_tokens` / `usage.completion_tokens`.
- POST {base}/v1/ocr — per docs: body `model`, `document` (`{"type":
  "document_url", "document_url": ...}`), `pages` (0-based list); response
  `pages[].index`, `pages[].markdown`, `model`, `usage_info.pages_processed`.
  NOT shown: whether a base64 `data:` URL is accepted for `document_url`, and the
  field name of the image variant (assumed `{"type": "image_url", "image_url": ...}`).
- Error statuses are not documented on the pages accessed. Mapping assumed here:
  429 → rate limited (quota if the body mentions quota/limit exhaustion),
  401/403 → auth, 408/504 and timeouts → timeout, other 5xx → server error,
  other 4xx → bad request.

No `-latest` model IDs are accepted (enforced in Settings and here).
"""

from __future__ import annotations

import base64
import json
from typing import Any

import httpx

from cargomind.adapters.model.base import (
    AuthError,
    BadRequestError,
    ChatRequest,
    ChatResult,
    InvalidResponseError,
    ModelError,
    OcrPage,
    OcrResult,
    ProviderTimeoutError,
    QuotaExceededError,
    RateLimitedError,
    ServerError,
)

SHAPES_VERIFIED = False  # set True only after the first approved live call (Phase 3c)
_QUOTA_MARKERS = ("quota", "insufficient", "exceeded your", "monthly limit", "billing")


def _reject_latest(model_id: str) -> str:
    if not model_id or "latest" in model_id.lower():
        raise ValueError("a pinned dated model ID is required; '-latest' is never accepted")
    return model_id


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(float(value), 0.0)
    except ValueError:
        return None  # HTTP-date form not used here


def _raise_for_status(response: httpx.Response) -> None:
    status = response.status_code
    if status < 400:
        return
    # Never include the response body in the error: it could echo document content.
    if status == 429:
        body = response.text.lower()[:2000]
        if any(marker in body for marker in _QUOTA_MARKERS):
            raise QuotaExceededError(f"HTTP {status}", retry_after=_retry_after(response))
        raise RateLimitedError(f"HTTP {status}", retry_after=_retry_after(response))
    if status in (401, 403):
        raise AuthError(f"HTTP {status}")
    if status in (408, 504):
        raise ProviderTimeoutError(f"HTTP {status}")
    if status >= 500:
        raise ServerError(f"HTTP {status}", retry_after=_retry_after(response))
    raise BadRequestError(f"HTTP {status}")


def _int_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) and value >= 0 else None


class MistralAdapter:
    provider = "mistral"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model_id: str,
        ocr_model_id: str | None,
        timeout_seconds: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model_id = _reject_latest(model_id)
        self.ocr_model_id = _reject_latest(ocr_model_id) if ocr_model_id else None
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            timeout=timeout_seconds,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self._client.post(path, json=body)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("request timed out") from exc
        except httpx.HTTPError as exc:
            raise ServerError(f"transport error: {type(exc).__name__}") from exc
        _raise_for_status(response)
        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise InvalidResponseError("response is not JSON") from exc
        if not isinstance(data, dict):
            raise InvalidResponseError("response is not a JSON object")
        return data

    def chat_json(self, request: ChatRequest) -> ChatResult:
        body = {
            "model": self.model_id,
            "messages": request.messages,
            "temperature": request.temperature,
            "max_tokens": request.max_output_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": request.schema_name,
                    "schema": request.json_schema,
                    "strict": True,
                },
            },
        }
        data = self._post("/v1/chat/completions", body)
        try:
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise InvalidResponseError("missing choices[0].message.content") from exc
        if isinstance(content, list):  # chunked content, if returned: join text parts
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        if not isinstance(content, str):
            raise InvalidResponseError("content is not a string")
        raw_usage = data.get("usage")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        return ChatResult(
            content=content,
            input_tokens=_int_or_none(usage.get("prompt_tokens")),
            output_tokens=_int_or_none(usage.get("completion_tokens")),
            provider_model=data.get("model") if isinstance(data.get("model"), str) else None,
            finish_reason=choice.get("finish_reason") if isinstance(choice, dict) else None,
        )

    def ocr(self, content: bytes, media_type: str, pages: list[int] | None) -> OcrResult:
        if self.ocr_model_id is None:
            raise ModelError("no OCR model configured")
        data_url = f"data:{media_type};base64,{base64.b64encode(content).decode('ascii')}"
        if media_type == "application/pdf":
            document: dict[str, Any] = {"type": "document_url", "document_url": data_url}
        else:
            document = {"type": "image_url", "image_url": data_url}
        body: dict[str, Any] = {"model": self.ocr_model_id, "document": document}
        if pages is not None:
            body["pages"] = pages
        data = self._post("/v1/ocr", body)
        raw_pages = data.get("pages")
        if not isinstance(raw_pages, list):
            raise InvalidResponseError("missing pages[]")
        out: list[OcrPage] = []
        for item in raw_pages:
            if not isinstance(item, dict) or not isinstance(item.get("index"), int):
                raise InvalidResponseError("page without integer index")
            text = item.get("markdown")
            out.append(OcrPage(index=item["index"], text=text if isinstance(text, str) else ""))
        raw_usage = data.get("usage_info")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        return OcrResult(
            pages=out,
            pages_processed=_int_or_none(usage.get("pages_processed")),
            provider_model=data.get("model") if isinstance(data.get("model"), str) else None,
        )
