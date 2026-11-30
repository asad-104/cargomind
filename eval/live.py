"""Live dev runs (Phase 4b) with hard caps enforced before every HTTP request.

`CappedAdapter` wraps the real Gemini adapter. Every chat request (including the gateway's
retries after 429/5xx) counts as one request for its model; a request is refused if it
would exceed the model's request cap, or if the provider-reported input tokens so far
plus this request's estimate would exceed the token cap. Any model without a cap (the
fallback) is refused outright. Counters are persisted in the run directory so a resumed
run continues from the same totals. Dev split only (eval/guard.py keeps held-out locked).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cargomind.adapters.model.base import ChatRequest, ChatResult, OcrResult
from cargomind.adapters.model.gemini import GeminiAdapter
from cargomind.services.model_gateway import estimate_input_tokens


class CapReachedError(Exception):
    """The next request would exceed an approved cap; arms that need this model stop
    (resumable). Raised before anything is sent, so the shared usage ledger cancels the
    reservation instead of counting it (ADR 0041)."""

    request_sent = False

    def __init__(self, model: str, message: str) -> None:
        super().__init__(message)
        self.model = model


@dataclass
class Cap:
    requests: int
    input_tokens: int


@dataclass
class Usage:
    path: Path
    requests: dict[str, int] = field(default_factory=dict)
    input_tokens: dict[str, int] = field(default_factory=dict)
    reported_missing: dict[str, int] = field(default_factory=dict)  # calls without usage
    http_errors: dict[str, int] = field(default_factory=dict)
    http_5xx: dict[str, int] = field(default_factory=dict)
    pauses: list[dict[str, Any]] = field(default_factory=list)  # circuit-breaker pauses
    models_list_requests: int = 0

    @classmethod
    def load(cls, path: Path) -> Usage:
        if path.exists():
            data = json.loads(path.read_text())
            return cls(path=path, **data)
        return cls(path=path)

    def save(self) -> None:
        data = {k: v for k, v in self.__dict__.items() if k != "path"}
        self.path.write_text(json.dumps(data, indent=1, sort_keys=True))


class CappedAdapter:
    def __init__(self, inner: GeminiAdapter, caps: dict[str, Cap], usage: Usage) -> None:
        self.inner = inner
        self.caps = caps
        self.usage = usage
        self.provider = inner.provider
        self.model_id = inner.model_id
        self.ocr_model_id = inner.ocr_model_id
        #: Called after every request (progress lines); set by the runner.
        self.after_request: Callable[[], None] | None = None

    def chat_json(self, request: ChatRequest) -> ChatResult:
        model = request.model_id or self.inner.model_id
        cap = self.caps.get(model)
        if cap is None:
            raise CapReachedError(model, f"{model}: no approved cap (0 requests)")
        used = self.usage.requests.get(model, 0)
        tokens = self.usage.input_tokens.get(model, 0)
        estimate = estimate_input_tokens(request)
        if used + 1 > cap.requests:
            raise CapReachedError(model, f"{model}: request cap {cap.requests} reached")
        if tokens + estimate > cap.input_tokens:
            raise CapReachedError(
                model,
                f"{model}: input-token cap {cap.input_tokens} would be exceeded "
                f"({tokens} used + {estimate} estimated)",
            )
        self.usage.requests[model] = used + 1
        self.usage.save()
        try:
            result = self.inner.chat_json(request)
        except Exception as exc:
            self.usage.http_errors[model] = self.usage.http_errors.get(model, 0) + 1
            status = getattr(exc, "http_status", None)
            if status is not None and status >= 500:
                self.usage.http_5xx[model] = self.usage.http_5xx.get(model, 0) + 1
            self.usage.save()
            if self.after_request is not None:
                self.after_request()
            raise
        if result.input_tokens is None:
            # Unknown usage: count the estimate so the cap stays conservative.
            self.usage.reported_missing[model] = self.usage.reported_missing.get(model, 0) + 1
        self.usage.input_tokens[model] = tokens + (result.input_tokens or estimate)
        self.usage.save()
        if self.after_request is not None:
            self.after_request()
        return result

    def ocr(self, content: bytes, media_type: str, pages: list[int] | None) -> OcrResult:
        return self.inner.ocr(content, media_type, pages)

    def list_models_once(self) -> list[dict[str, Any]]:
        self.usage.models_list_requests += 1
        self.usage.save()
        models = self.inner.list_models(max_pages=1)
        self.usage.models_list_requests += self.inner.last_list_pages - 1
        self.usage.save()
        return models
