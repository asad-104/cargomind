"""FakeModelAdapter for tests: scripted responses, records every request.

A responder receives the request and returns a ChatResult or raises a
ModelError. No network access is possible.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from cargomind.adapters.model.base import (
    ChatRequest,
    ChatResult,
    OcrResult,
    RecordedCall,
)

ChatResponder = Callable[[ChatRequest], ChatResult]
OcrResponder = Callable[[bytes, str, list[int] | None], OcrResult]


@dataclass
class FakeModelAdapter:
    chat_responder: ChatResponder
    ocr_responder: OcrResponder | None = None
    provider: str = "fake"
    model_id: str = "fake-model-2601"
    ocr_model_id: str | None = "fake-ocr-2601"
    calls: list[RecordedCall] = field(default_factory=list)

    def chat_json(self, request: ChatRequest) -> ChatResult:
        self.calls.append(RecordedCall("chat", request=request))
        return self.chat_responder(request)

    def ocr(self, content: bytes, media_type: str, pages: list[int] | None) -> OcrResult:
        self.calls.append(RecordedCall("ocr", media_type=media_type, pages=pages))
        if self.ocr_responder is None:
            raise AssertionError("FakeModelAdapter: no OCR responder configured")
        return self.ocr_responder(content, media_type, pages)
