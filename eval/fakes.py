"""Offline model stand-in for runner tests and smoke runs (no API calls).

`TruthResponder` answers every request from ground truth: extraction (page or whole
document, text or image), classification and the checker. It identifies the page behind
a request by its exact page text, or by the SHA-256 of the page image as the production
pipeline renders it. It is a test double, never a source of reported results.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from cargomind.adapters.model.base import ChatRequest, ChatResult
from cargomind.db.enums import DetectedFileType
from cargomind.pipeline.schemas import PAGE_SCHEMAS
from cargomind.pipeline.types import DocType
from cargomind.services.processing import PipelineHandler, _Doc
from eval.arms import opaque_id
from eval.pagetext import PageText

_BLOCK = re.compile(r'<document_text id="(\w+)">\n(.*)\n</document_text id="\1">', re.DOTALL)
_PAGE_SPLIT = re.compile(r"^=== Page \d+ of \d+ ===\n", re.MULTILINE)


def _value(fields: dict[str, str], path: str) -> dict[str, str | None]:
    v = fields.get(path)
    return {"value": v, "excerpt": v}


def answer_for(doc_type: str, fields: dict[str, str]) -> dict[str, Any]:
    """A schema-shaped answer for one page (or a whole document) from flat truth paths."""
    model = PAGE_SCHEMAS[DocType(doc_type)]
    out: dict[str, Any] = {}
    for name in model.model_fields:
        if name == "container_numbers":
            n = sum(1 for p in fields if p.startswith("container_numbers["))
            out[name] = [_value(fields, f"container_numbers[{i}]") for i in range(n)]
        elif name == "line_items":
            idx = sorted(
                {int(m.group(1)) for p in fields if (m := re.match(r"line_items\[(\d+)\]", p))}
            )
            line_model = model.model_fields["line_items"].annotation.__args__[0]  # type: ignore[union-attr]
            out[name] = [
                {k: _value(fields, f"line_items[{i}].{k}") for k in line_model.model_fields}
                for i in idx
            ]
        elif name in {"shipper", "consignee"}:  # schema-v2: name and address
            name_path = f"{name}.name" if f"{name}.name" in fields else name
            out[name] = {
                "name": _value(fields, name_path),
                "address": _value(fields, f"{name}.address"),
            }
        else:
            out[name] = _value(fields, name)
    return out


class TruthResponder:
    def __init__(self, folders: list[Path], pagetext: PageText, handler: PipelineHandler) -> None:
        self.by_text: dict[str, tuple[dict[str, Any], dict[str, Any], int]] = {}
        self.by_image: dict[str, tuple[dict[str, Any], dict[str, Any], int]] = {}
        self.truth_by_bundle: dict[str, dict[str, Any]] = {}
        for folder in folders:
            truth = json.loads((folder / "truth.json").read_text())
            self.truth_by_bundle[opaque_id(truth["bundle_id"])] = truth
            for d in truth["documents"]:
                path = folder / d["file"]
                pages = pagetext.read(path)
                sha = hashlib.sha256(path.read_bytes()).hexdigest()
                doc = _Doc(sha, sha, path, DetectedFileType.pdf)
                handler._images = {}
                for i, (text, source) in enumerate(pages):
                    if text.strip():
                        self.by_text[text] = (truth, d, i + 1)
                    if source != "text_layer":  # only these pages are ever sent as images
                        image = handler._page_image(doc, i)
                        self.by_image[hashlib.sha256(image.data).hexdigest()] = (truth, d, i + 1)
                handler._images = {}

    def _locate(self, request: ChatRequest) -> tuple[dict[str, Any], dict[str, Any], int | None]:
        if request.images:
            hit = self.by_image[hashlib.sha256(request.images[0].data).hexdigest()]
            return hit[0], hit[1], hit[2] if len(request.images) == 1 else None
        m = _BLOCK.search(request.messages[-1]["content"])
        assert m is not None  # noqa: S101
        text = m.group(2)
        if text.startswith("=== Page "):
            first = _PAGE_SPLIT.split(text)[1]
            for candidate, hit in self.by_text.items():
                if first.startswith(candidate) or candidate.startswith(first):
                    return hit[0], hit[1], None
        if text in self.by_text:
            hit = self.by_text[text]
            return hit[0], hit[1], hit[2]
        # Classification of a whole document: the pages joined with newlines.
        for candidate, hit in self.by_text.items():
            if text.startswith(candidate):
                return hit[0], hit[1], None
        raise KeyError("request text not found in the truth index")

    def __call__(self, request: ChatRequest) -> ChatResult:
        schema = request.json_schema
        props = schema.get("properties", {})
        if "discrepancies" in props:
            m = _BLOCK.search(request.messages[-1]["content"])
            assert m is not None  # noqa: S101
            truth = self.truth_by_bundle[json.loads(m.group(2))["shipment_reference"]]
            content: Any = {
                "discrepancies": [
                    {
                        "type": k["type"],
                        "canonical_field": k["field"],
                        "document_ids": k["documents"],
                        "explanation": "from ground truth",
                    }
                    for k in truth["discrepancies"]
                ]
            }
        elif "doc_type" in props:
            _, d, _ = self._locate(request)
            content = {"doc_type": d["doc_type"]}
        else:
            _, d, page = self._locate(request)
            fields = {
                f["path"]: f["value"] for f in d["fields"] if page is None or f["page"] == page
            }
            if page is None:  # whole document: re-index line items across pages
                fields = _whole(d)
            content = answer_for(d["doc_type"], fields)
        text = json.dumps(content)
        return ChatResult(text, 300, len(text) // 4, f"{request.model_id}", "STOP", None)


def _whole(d: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    offset = 0
    for page in range(1, d["pages"] + 1):
        on_page = [f for f in d["fields"] if f["page"] == page]
        count = 0
        for f in on_page:
            m = re.match(r"line_items\[(\d+)\]\.(\w+)", f["path"])
            if m:
                out[f"line_items[{int(m.group(1)) + offset}].{m.group(2)}"] = f["value"]
                count = max(count, int(m.group(1)) + 1)
            else:
                out.setdefault(f["path"], f["value"])
        offset += count
    return out
