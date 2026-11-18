"""Deterministic fake models for pipeline tests (no network).

`HonestFake` reads only the text inside the delimited data block of the user
message and fills schema fields from "Label: value" lines, using the whole line
as the verbatim excerpt. Line items are lines like
"Item: <description> | <quantity> | <unit price> | <line total>" (invoice/PO) or
"Item: <description> | <quantity> | <packages> | <gross> | <net>" (packing list).

Hooks let a test override fields (to simulate an obedient or wrong model).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from cargomind.adapters.model.base import ChatRequest, ChatResult, OcrPage, OcrResult

LABELS: dict[str, tuple[str, ...]] = {
    "invoice_number": ("Invoice No",),
    "invoice_date": ("Invoice Date",),
    "po_number": ("PO Number",),
    "packing_list_number": ("Packing List No",),
    "bl_number": ("B/L No",),
    "order_date": ("Order Date",),
    "reference_number": ("Reference",),
    "certificate_number": ("Certificate No",),
    "shipper": ("Shipper",),
    "consignee": ("Consignee",),
    "origin": ("Port of Loading", "Origin"),
    "destination": ("Port of Discharge", "Destination"),
    "currency": ("Currency",),
    "invoice_total": ("Invoice Total",),
    "total_amount": ("Order Total",),
    "total_quantity": ("Total Quantity",),
    "package_count": ("Packages",),
    "gross_weight": ("Gross Weight",),
    "net_weight": ("Net Weight",),
}
_BLOCK = re.compile(r'<document_text id="(\w+)">\n(.*)\n</document_text id="\1">', re.DOTALL)
EMPTY = {"value": None, "excerpt": None}

Override = Callable[[dict[str, Any], str], dict[str, Any]]


def page_text_of(request: ChatRequest) -> str:
    user = request.messages[-1]["content"]
    match = _BLOCK.fullmatch(user)
    assert match, "user message must contain only the delimited data block"
    return match.group(2)


def _find(lines: list[str], labels: tuple[str, ...]) -> dict[str, str | None]:
    for line in lines:
        for label in labels:
            if line.startswith(f"{label}:"):
                return {"value": line.split(":", 1)[1].strip(), "excerpt": line}
    return dict(EMPTY)


def honest_answer(schema: dict[str, Any], text: str) -> dict[str, Any]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    answer: dict[str, Any] = {}
    for name in schema["properties"]:
        if name == "container_numbers":
            answer[name] = [
                {"value": line.split(":", 1)[1].strip(), "excerpt": line}
                for line in lines
                if line.startswith("Container:")
            ]
        elif name == "line_items":
            items = []
            for line in lines:
                if not line.startswith("Item:"):
                    continue
                parts = [p.strip() for p in line.split(":", 1)[1].split("|")]

                def v(i: int, parts: list[str] = parts, line: str = line) -> dict[str, Any]:
                    return {"value": parts[i], "excerpt": line} if i < len(parts) else dict(EMPTY)

                if len(parts) == 5:  # packing line
                    items.append(
                        {
                            "description": v(0),
                            "quantity": v(1),
                            "package_count": v(2),
                            "gross_weight": v(3),
                            "net_weight": v(4),
                        }
                    )
                else:
                    items.append(
                        {
                            "description": v(0),
                            "quantity": v(1),
                            "unit_price": v(2),
                            "line_total": v(3),
                        }
                    )
            answer[name] = items
        elif name in {"shipper", "consignee"}:  # schema-v2: name and address
            answer[name] = {"name": _find(lines, LABELS[name]), "address": dict(EMPTY)}
        else:
            answer[name] = _find(lines, LABELS.get(name, ()))
    return answer


class HonestFake:
    """Callable chat responder; records requests in `requests`."""

    def __init__(
        self,
        override: Override | None = None,
        content: Callable[[ChatRequest, int], str] | None = None,
        classify_as: str = "other_unknown",
        tokens: tuple[int, int] = (120, 40),
    ) -> None:
        self.override = override
        self.content = content
        self.classify_as = classify_as
        self.tokens = tokens
        self.requests: list[ChatRequest] = []

    def __call__(self, request: ChatRequest) -> ChatResult:
        self.requests.append(request)
        number = len(self.requests)
        if self.content is not None:
            text = self.content(request, number)
        elif request.schema_name == "document_classification":
            text = json.dumps({"doc_type": self.classify_as})
        else:
            answer = honest_answer(request.json_schema, page_text_of(request))
            if self.override is not None:
                answer = self.override(answer, page_text_of(request))
            text = json.dumps(answer)
        return ChatResult(text, self.tokens[0], self.tokens[1], "fake-model-2601", "stop")


def ocr_from(pages: list[str]) -> Callable[[bytes, str, list[int] | None], OcrResult]:
    def responder(content: bytes, media_type: str, wanted: list[int] | None) -> OcrResult:
        indices = wanted if wanted is not None else list(range(len(pages)))
        return OcrResult([OcrPage(i, pages[i]) for i in indices], len(indices), "fake-ocr-2601")

    return responder


class FakeOcr:
    """Deterministic OCR engine for tests: returns the given page texts in call order."""

    name = "fake-ocr"

    def __init__(self, texts: list[str] | None = None, available: bool = True) -> None:
        self.texts = texts or [""]
        self._available = available
        self.calls = 0

    def available(self) -> bool:
        return self._available

    def version(self) -> str:
        return "fake-ocr 1.0"

    def image_to_text(self, data: bytes) -> str:
        text = self.texts[min(self.calls, len(self.texts) - 1)]
        self.calls += 1
        return text
