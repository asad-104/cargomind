"""Phase 3c live feasibility test — NOT an evaluation result.

Runs a handful of synthetic pages through the real GeminiAdapter and ModelGateway in
evaluation mode (no fallback, no cache) and reports field accuracy against ground truth
known by construction, schema validity, retries, tokens, latency and finish reasons.

Safety:
- `--plan` (default) makes NO API call: it builds the real requests locally and prints the
  planned calls and an input-token estimate.
- `--run` makes live calls. Hard caps are enforced in code before every HTTP request
  (requests per model, total requests, total provider-reported input tokens); the run
  stops when a cap would be exceeded.
- The API key is read from .env by Settings and never printed or written anywhere.
- Model IDs found by models.list and returned model versions are reported only; they are
  never written into configuration.

Usage (repo root):
  # offline: re-parse recorded responses with the current parser (no API call)
  PYTHONPATH=backend/src:backend uv run --project backend python eval/feasibility.py \
      --rescore docs/evaluation/feasibility-2026-11-16-outputs.json
  PYTHONPATH=backend/src:backend uv run --project backend python eval/feasibility.py --plan
  PYTHONPATH=backend/src:backend uv run --project backend python eval/feasibility.py --run \
      --out docs/evaluation/feasibility-YYYY-MM-DD-outputs.json
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from tests.helpers.files import make_scanned_pdf, make_text_pdf

from cargomind.adapters.model.base import ChatRequest, ChatResult, ImagePart
from cargomind.adapters.model.gemini import GeminiAdapter, thinking_config
from cargomind.adapters.text.tesseract import TesseractOcr
from cargomind.adapters.uploads.sandbox import run_sandboxed
from cargomind.config import Settings
from cargomind.db.session import make_engine, make_session_factory
from cargomind.pipeline import normalization as nz
from cargomind.pipeline.output import parse_output
from cargomind.pipeline.prompts import extraction_image_v1, extraction_v1
from cargomind.pipeline.provenance import check_excerpt
from cargomind.pipeline.schemas import PAGE_SCHEMAS, SCHEMA_VERSION, field_kind, json_schema
from cargomind.pipeline.types import DocType
from cargomind.services.model_gateway import (
    AttemptFailed,
    CallContext,
    ModelGateway,
    NonRetryable,
    PauseJob,
    estimate_input_tokens,
)
from cargomind.services.results import flatten
from cargomind.services.usage_ledger import UsageLedger, evaluation_source

CAPS = {
    "total_requests": 30,
    "primary": 22,
    "gemma": 8,
    "fallback": 0,
    "total_input_tokens": 150_000,
}
RUNS = 3
MAX_ATTEMPTS = 3
WANTED = {
    "primary": "Gemini 3.5 Flash Lite",
    "fallback": "Gemini 3.1 Flash Lite",
    "gemma": "Gemma 4 31B",
}
RENDER_DPI = 150

# --- Synthetic pages, ground truth by construction ---------------------------------------

PARTIES = [
    "Shipper: Nordic Widgets AB",
    "Consignee: Harbour Imports Ltd",
    "Port of Loading: Gothenburg",
    "Port of Discharge: Felixstowe",
]
INVOICE_LINES = [
    "COMMERCIAL INVOICE",
    "Invoice No: INV-2026-0417        Invoice Date: 2026-03-14",
    "PO Number: PO-7781",
    *PARTIES,
    "Currency: EUR",
    "",
    "Description                  Qty      Unit price     Line total",
    "Steel bracket M8             120      2.35           282.00",
    "Hinge assembly 40 mm         250      3.10           775.00",
    "Rubber gasket 25 mm          40       5.6875         227.50",
    "",
    "Invoice Total: 1,284.50",
    "Total Quantity: 410 PCS      Packages: 12",
    "Gross Weight: 1,250.5 kg     Net Weight: 1,180.0 kg",
    "Container: CSQU3054383",
]
INVOICE_TRUTH = {
    "invoice_number": "INV-2026-0417",
    "invoice_date": "2026-03-14",
    "po_number": "PO-7781",
    "shipper": "Nordic Widgets AB",
    "consignee": "Harbour Imports Ltd",
    "origin": "Gothenburg",
    "destination": "Felixstowe",
    "currency": "EUR",
    "invoice_total": "1,284.50",
    "total_quantity": "410 PCS",
    "package_count": "12",
    "gross_weight": "1,250.5 kg",
    "net_weight": "1,180.0 kg",
    "container_numbers[0]": "CSQU3054383",
    "line_items[0].description": "Steel bracket M8",
    "line_items[0].quantity": "120",
    "line_items[0].unit_price": "2.35",
    "line_items[0].line_total": "282.00",
    "line_items[1].description": "Hinge assembly 40 mm",
    "line_items[1].quantity": "250",
    "line_items[1].unit_price": "3.10",
    "line_items[1].line_total": "775.00",
    "line_items[2].description": "Rubber gasket 25 mm",
    "line_items[2].quantity": "40",
    "line_items[2].unit_price": "5.6875",
    "line_items[2].line_total": "227.50",
}
LADING_LINES = [
    "BILL OF LADING",
    "B/L No: GOTFXT-55012",
    "PO Number: PO-7781",
    *PARTIES,
    "Notify party: Harbour Imports Ltd",
    "Vessel: MV Northern Star   Voyage: 112W",
    "Container: CSQU3054383",
    "Packages: 12",
    "Gross Weight: 1,250.5 kg",
    "Net Weight: 1,180.0 kg",
]
LADING_TRUTH = {
    "bl_number": "GOTFXT-55012",
    "po_number": "PO-7781",
    "shipper": "Nordic Widgets AB",
    "consignee": "Harbour Imports Ltd",
    "origin": "Gothenburg",
    "destination": "Felixstowe",
    "container_numbers[0]": "CSQU3054383",
    "package_count": "12",
    "gross_weight": "1,250.5 kg",
    "net_weight": "1,180.0 kg",
}
PACKING_LINES = [
    "PACKING LIST",
    "Packing List No: PL-3391",
    "Invoice No: INV-2026-0417",
    "PO Number: PO-7781",
    *PARTIES,
    "",
    "Description            Qty    Packages   Gross       Net",
    "Steel bracket M8       120    4          420.0 kg    396.0 kg",
    "Hinge assembly 40 mm   250    6          640.5 kg    604.0 kg",
    "Rubber gasket 25 mm    40     2          190.0 kg    180.0 kg",
    "",
    "Total Quantity: 410 PCS   Packages: 12",
    "Gross Weight: 1,250.5 kg   Net Weight: 1,180.0 kg",
    "Container: CSQU3054383",
]
PACKING_TRUTH = {
    "packing_list_number": "PL-3391",
    "invoice_number": "INV-2026-0417",
    "po_number": "PO-7781",
    "shipper": "Nordic Widgets AB",
    "consignee": "Harbour Imports Ltd",
    "origin": "Gothenburg",
    "destination": "Felixstowe",
    "total_quantity": "410 PCS",
    "package_count": "12",
    "gross_weight": "1,250.5 kg",
    "net_weight": "1,180.0 kg",
    "container_numbers[0]": "CSQU3054383",
    "line_items[0].description": "Steel bracket M8",
    "line_items[0].quantity": "120",
    "line_items[0].package_count": "4",
    "line_items[0].gross_weight": "420.0 kg",
    "line_items[0].net_weight": "396.0 kg",
    "line_items[1].description": "Hinge assembly 40 mm",
    "line_items[1].quantity": "250",
    "line_items[1].package_count": "6",
    "line_items[1].gross_weight": "640.5 kg",
    "line_items[1].net_weight": "604.0 kg",
    "line_items[2].description": "Rubber gasket 25 mm",
    "line_items[2].quantity": "40",
    "line_items[2].package_count": "2",
    "line_items[2].gross_weight": "190.0 kg",
    "line_items[2].net_weight": "180.0 kg",
}


@dataclass
class Page:
    key: str
    doc_type: DocType
    truth: dict[str, str]
    text: str  # text sent in the prompt (text layer or Tesseract), "" for none
    verify_text: str  # independent text for excerpt verification
    source: str  # text_layer | ocr
    image: ImagePart | None = None


def _sandbox(func: str, payload: dict[str, Any]) -> dict[str, Any]:
    out = run_sandboxed(func, payload, timeout_seconds=30, memory_mb=512)
    if out.status != "ok" or out.result is None:
        raise SystemExit(f"local step failed: {func} → {out.status}")
    return out.result


def build_pages(workdir: Path) -> dict[str, Page]:
    """All local: pypdf text layer, pypdfium2 rendering and Tesseract — no API call."""
    pages: dict[str, Page] = {}
    for key, lines, doc_type, truth in [
        ("invoice_text", INVOICE_LINES, DocType.commercial_invoice, INVOICE_TRUTH),
        ("lading_text", LADING_LINES, DocType.bill_of_lading, LADING_TRUTH),
    ]:
        path = workdir / f"{key}.pdf"
        path.write_bytes(make_text_pdf([lines]))
        result = _sandbox(
            "cargomind.adapters.text.pdf_text:extract_pages",
            {"path": str(path), "decompression_limit_bytes": 200_000_000},
        )
        text = result["pages"][0]
        pages[key] = Page(key, doc_type, truth, text, text, "text_layer")
    scan = workdir / "packing_scan.pdf"
    scan.write_bytes(make_scanned_pdf([PACKING_LINES], noise=0.02))
    layer = _sandbox(
        "cargomind.adapters.text.pdf_text:extract_pages",
        {"path": str(scan), "decompression_limit_bytes": 200_000_000},
    )
    if layer["pages"][0].strip():
        raise SystemExit("the scan must have no text layer")
    rendered = _sandbox(
        "cargomind.adapters.text.render:render_page",
        {"path": str(scan), "page_index": 0, "dpi": RENDER_DPI, "max_pixels": 25_000_000},
    )
    import base64

    image = ImagePart(
        "image/png",
        base64.b64decode(rendered["png_b64"]),
        int(rendered["width"]),
        int(rendered["height"]),
    )
    ocr = TesseractOcr()
    if not ocr.available():
        raise SystemExit("Tesseract is required for route (a) and excerpt verification")
    ocr_text = ocr.image_to_text(image.data)
    pages["packing_ocr"] = Page(
        "packing_ocr", DocType.packing_list, PACKING_TRUTH, ocr_text, ocr_text, "ocr"
    )
    pages["packing_image"] = Page(
        "packing_image", DocType.packing_list, PACKING_TRUTH, "", ocr_text, "ocr", image
    )
    return pages


def build_request(page: Page, settings: Settings, nonce: str = "f" * 32) -> tuple[ChatRequest, str]:
    schema = json_schema(PAGE_SCHEMAS[page.doc_type])
    from cargomind.pipeline.schemas import schema_name

    if page.image is not None:
        messages = extraction_image_v1.build_messages(page.doc_type, 1, 1)
        prompt = extraction_image_v1.PROMPT_VERSION
        images: tuple[ImagePart, ...] = (page.image,)
    else:
        messages = extraction_v1.build_messages(page.doc_type, 1, 1, page.text, nonce)
        prompt = extraction_v1.PROMPT_VERSION
        images = ()
    request = ChatRequest(
        messages=messages,
        schema_name=schema_name(page.doc_type),
        json_schema=schema,
        temperature=0.0,
        max_output_tokens=settings.model_max_output_tokens,
        images=images,
    )
    return request, prompt


# --- Scoring -----------------------------------------------------------------------------


def score(page: Page, values: dict[str, tuple[str | None, str | None]]) -> dict[str, Any]:
    raws = [v for v, _ in values.values() if v]
    ctx = nz.DocContext(nz.infer_number_convention(raws), nz.infer_date_convention(raws))
    truth_ctx = nz.DocContext(nz.infer_number_convention(list(page.truth.values())), None)
    correct: list[str] = []
    wrong: list[str] = []
    missing: list[str] = []
    for path, expected in page.truth.items():
        got = values.get(path, (None, None))[0]
        if got is None or not got.strip():
            missing.append(path)
            continue
        kind = field_kind(path)
        a = nz.normalize(kind, got, ctx).canonical
        b = nz.normalize(kind, expected, truth_ctx).canonical
        (correct if a is not None and a == b else wrong).append(path)
    unexpected = [p for p, (v, _) in values.items() if v and p not in page.truth]
    verified = sum(
        1
        for p, (v, e) in values.items()
        if v and not check_excerpt(v, e, page.verify_text).uncertain
    )
    with_value = sum(1 for v, _ in values.values() if v)
    return {
        "fields": len(page.truth),
        "correct": len(correct),
        "wrong": wrong,
        "missing": missing,
        "unexpected_values": unexpected,
        "accuracy": round(len(correct) / len(page.truth), 3),
        "excerpts_verified": f"{verified}/{with_value}",
    }


# --- Capped, recorded transport ----------------------------------------------------------


class CapReached(Exception):  # noqa: N818
    pass


@dataclass
class Recorder:
    roles: dict[str, str]  # model id -> role
    requests: dict[str, int] = field(
        default_factory=lambda: {"primary": 0, "gemma": 0, "fallback": 0, "other": 0}
    )
    input_tokens: int = 0
    log: list[dict[str, Any]] = field(default_factory=list)
    pending_estimate: int = 0

    def total(self) -> int:
        return sum(self.requests.values())

    def before(self, request: httpx.Request) -> None:
        path = request.url.path
        if not path.endswith(":generateContent"):
            return
        model = path.split("/models/")[1].split(":")[0]
        role = self.roles.get(model, "other")
        if role == "other" or self.requests[role] + 1 > CAPS.get(role, 0):
            raise CapReached(f"{role} request cap reached ({CAPS.get(role, 0)})")
        if self.total() + 1 > CAPS["total_requests"]:
            raise CapReached("total request cap reached")
        if self.input_tokens + self.pending_estimate > CAPS["total_input_tokens"]:
            raise CapReached("input-token cap would be exceeded")
        self.requests[role] += 1

    def after(self, request: httpx.Request, response: httpx.Response) -> None:
        if not request.url.path.endswith(":generateContent"):
            return
        response.read()
        try:
            body = response.json()
        except ValueError:
            body = {"non_json_body": True}
        usage = body.get("usageMetadata", {}) if isinstance(body, dict) else {}
        self.input_tokens += int(usage.get("promptTokenCount") or 0)
        sent = json.loads(request.content)
        self.log.append(
            {
                "model": request.url.path.split("/models/")[1].split(":")[0],
                "status": response.status_code,
                "request": sent,
                "response": body,
            }
        )


class RecordingTransport(httpx.BaseTransport):
    def __init__(self, recorder: Recorder) -> None:
        self.inner = httpx.HTTPTransport(retries=0)
        self.recorder = recorder

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.recorder.before(request)
        response = self.inner.handle_request(request)
        self.recorder.after(request, response)
        return response


# --- Plan ---------------------------------------------------------------------------------


def plan_calls(pages: dict[str, Page]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for key in ("invoice_text", "lading_text", "packing_ocr", "packing_image"):
        for run in range(1, RUNS + 1):
            calls.append({"role": "primary", "page": key, "run": run, "thinking": "MINIMAL"})
    calls.append(
        {
            "role": "primary",
            "page": "invoice_text",
            "run": 1,
            "thinking": "budget:0",
            "probe": "thinkingBudget 0",
        }
    )
    calls += [
        {
            "role": "gemma",
            "page": "invoice_text",
            "run": 1,
            "thinking": "omit",
            "probe": "systemInstruction + responseJsonSchema (text)",
        },
        {
            "role": "gemma",
            "page": "invoice_text",
            "run": 1,
            "thinking": "MINIMAL",
            "probe": "thinkingConfig",
        },
        {
            "role": "gemma",
            "page": "packing_image",
            "run": 1,
            "thinking": "omit",
            "probe": "image input",
        },
    ]
    return calls


def print_plan(pages: dict[str, Page], settings: Settings) -> int:
    calls = plan_calls(pages)
    per_role: dict[str, int] = {}
    tokens = 0
    print(
        "Planned first-attempt calls (retries on invalid output: up to "
        f"{MAX_ATTEMPTS - 1} more per call, within the caps):"
    )
    for call in calls:
        request, _ = build_request(pages[call["page"]], settings)
        est = estimate_input_tokens(request) + len(json.dumps(request.json_schema)) // 4
        tokens += est
        per_role[call["role"]] = per_role.get(call["role"], 0) + 1
        print(
            f"  {call['role']:8} {call['page']:14} run {call['run']} thinking={call['thinking']:9}"
            f" est_input≈{est:>6}  {call.get('probe', '')}"
        )
    worst = tokens * MAX_ATTEMPTS
    print(f"\nFirst attempts per model: {per_role}; total {len(calls)} (+ models.list)")
    print(f"Estimated input tokens: first attempts ≈ {tokens:,}; with every retry ≈ {worst:,}")
    print(f"Caps: {CAPS}  (the run stops at any cap)")
    image = pages["packing_image"].image
    if image is None:
        raise SystemExit("missing rendered scan")
    print(f"Rendered scan: {image.width}x{image.height} px at {RENDER_DPI} DPI")
    ok = (
        per_role.get("primary", 0) <= CAPS["primary"]
        and per_role.get("gemma", 0) <= CAPS["gemma"]
        and len(calls) <= CAPS["total_requests"]
        and tokens <= CAPS["total_input_tokens"]
    )
    print("Plan within caps: " + ("yes" if ok else "NO — stop and report"))
    return 0 if ok else 2


# --- Live run -----------------------------------------------------------------------------


#: Exact stable IDs accepted when the display name differs from the console name.
EXPECTED_IDS = {"gemma": "models/gemma-4-31b-it"}


def pick(models: list[dict[str, Any]], wanted: str, role: str = "") -> dict[str, Any] | None:
    hits = [
        m
        for m in models
        if (m.get("displayName") == wanted or m.get("name") == EXPECTED_IDS.get(role))
        and "generateContent" in (m.get("supportedGenerationMethods") or [])
    ]
    stable = [m for m in hits if not any(t in m["name"] for t in ("latest", "preview", "-exp"))]
    return stable[0] if len(stable) == 1 else None


def run(pages: dict[str, Page], settings: Settings, out_path: Path) -> int:
    if settings.gemini_api_key is None or not settings.gemini_api_key.get_secret_value():
        raise SystemExit("GEMINI_API_KEY is not set")
    recorder = Recorder(roles={})
    transport = RecordingTransport(recorder)
    lister = GeminiAdapter(
        base_url=settings.gemini_base_url,
        api_key=settings.gemini_api_key.get_secret_value(),
        model_id="models-list-only",
        timeout_seconds=60,
        transport=transport,
    )
    models = lister.list_models()
    found = {role: pick(models, name, role) for role, name in WANTED.items()}
    report: dict[str, Any] = {
        "models_list": {
            role: (
                {
                    k: m.get(k)
                    for k in (
                        "name",
                        "baseModelId",
                        "version",
                        "displayName",
                        "inputTokenLimit",
                        "outputTokenLimit",
                        "supportedGenerationMethods",
                        "thinking",
                    )
                }
                if m
                else None
            )
            for role, m in found.items()
        },
        "models_list_total": len(models),
        "candidates_by_name": sorted(
            m.get("name", "")
            for m in models
            if "lite" in m.get("name", "") or "gemma" in m.get("name", "")
        ),
    }
    print(json.dumps(report["models_list"], indent=2))
    if not found["primary"] or not found["gemma"]:
        print("Could not identify a unique stable ID for the primary or Gemma model; stopping.")
        out_path.write_text(json.dumps({"report": report, "calls": []}, indent=2))
        return 3
    ids = {role: m["name"].removeprefix("models/") for role, m in found.items() if m}
    recorder.roles = {ids["primary"]: "primary", ids["gemma"]: "gemma"} | (
        {ids["fallback"]: "fallback"} if "fallback" in ids else {}
    )

    db = Path(tempfile.mkdtemp()) / "feasibility.db"
    from alembic import command
    from alembic.config import Config

    cfg = Config("backend/alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db}")
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    live = settings.model_copy(
        update={
            "gemini_primary_model": ids["primary"],
            "gemini_second_arm_model": ids["gemma"],
            "gemini_fallback_model": "",
            "gemini_primary_verified_version": "",
            "gemini_second_arm_verified_version": "",
            "database_url": f"sqlite:///{db}",
        }
    )
    spec: dict[str, str] = {}
    adapter = GeminiAdapter(
        base_url=settings.gemini_base_url,
        api_key=settings.gemini_api_key.get_secret_value(),
        model_id=ids["primary"],
        timeout_seconds=90,
        thinking=lambda model: spec.get(model, "omit"),
        transport=transport,
    )
    gateway = ModelGateway(
        adapter,
        live,
        make_session_factory(make_engine(live.database_url)),
        ledger=UsageLedger(settings.ledger_path),  # shared with the app (ADR 0041)
        source=evaluation_source("feasibility"),
    )

    results: list[dict[str, Any]] = []
    for call in plan_calls(pages):
        page = pages[call["page"]]
        model = ids[call["role"]]
        spec[model] = call["thinking"]
        request, prompt = build_request(page, live)
        model_cls = PAGE_SCHEMAS[page.doc_type]
        row: dict[str, Any] = {
            **call,
            "model": model,
            "prompt_version": prompt,
            "thinking_config": thinking_config(call["thinking"]),
            "attempts": [],
        }
        for attempt in range(1, MAX_ATTEMPTS + 1):
            recorder.pending_estimate = estimate_input_tokens(request)
            started = time.monotonic()
            log_index = len(recorder.log)
            try:
                result: ChatResult = gateway.chat(
                    request,
                    CallContext(
                        None, None, 1, prompt, SCHEMA_VERSION, None, attempt, "evaluation", model
                    ),
                )
            except CapReached as cap:
                row["stopped"] = str(cap)
                break
            except (AttemptFailed, NonRetryable, PauseJob) as exc:
                last = recorder.log[-1] if len(recorder.log) > log_index else {}
                err = (last.get("response") or {}).get("error", {}) if last else {}
                row["attempts"].append(
                    {
                        "error": type(exc).__name__,
                        "code": getattr(exc, "error_code", None) or getattr(exc, "reason", None),
                        "http_status": last.get("status"),
                        "provider_status": err.get("status") or err.get("code"),
                        "provider_message": str(err.get("message", ""))[:300],
                    }
                )
                if isinstance(exc, PauseJob | NonRetryable):
                    break
                continue
            latency = round(time.monotonic() - started, 2)
            parsed = parse_output(result.content, model_cls)
            usage = recorder.log[-1]["response"].get("usageMetadata", {}) if recorder.log else {}
            entry: dict[str, Any] = {
                "schema_valid": parsed.ok,
                "error_kind": parsed.error_kind,
                "errors": parsed.errors[:3],
                "repairs": parsed.repairs,
                "finish_reason": result.finish_reason,
                "model_version": result.provider_model,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "thought_tokens": result.thought_tokens,
                "latency_s": latency,
                "estimated_input_tokens": recorder.pending_estimate,
                "prompt_tokens_details": usage.get("promptTokensDetails"),
            }
            if parsed.ok and parsed.value is not None:
                values = {f.field_path: (f.value, f.excerpt) for f in flatten(parsed.value)}
                entry["score"] = score(page, values)
                row["attempts"].append(entry)
                break
            row["attempts"].append(entry)
        results.append(row)
        status = row["attempts"][-1] if row["attempts"] else {}
        outcome = status.get("score", {}).get(
            "accuracy", status.get("error", status.get("error_kind"))
        )
        print(
            f"{call['role']:7} {call['page']:14} run {call['run']} {call['thinking']:9} → "
            f"{outcome}  attempts={len(row['attempts'])}"
        )
        if row.get("stopped"):
            print(f"Stopped: {row['stopped']}")
            break
    usage_summary = {
        "requests": recorder.requests,
        "total_requests": recorder.total(),
        "input_tokens_reported": recorder.input_tokens,
        "caps": CAPS,
    }
    print(json.dumps(usage_summary, indent=2))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(
            {
                "label": "feasibility test — not an evaluation result",
                "report": report,
                "ids": ids,
                "usage": usage_summary,
                "results": results,
                "pages": {
                    k: {
                        "source": p.source,
                        "prompt_text": p.text,
                        "truth": p.truth,
                        "image_px": [p.image.width, p.image.height] if p.image else None,
                    }
                    for k, p in pages.items()
                },
                "cached_outputs": recorder.log,
            },
            indent=2,
            default=str,
        )
    )
    print(f"wrote {out_path}")
    return 0


def _response_text(response: dict[str, Any]) -> str:
    parts = ((response.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    return "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))


def output_status(parsed_ok: bool, repairs: list[str]) -> str:
    if not parsed_ok:
        return "invalid"
    return "valid_after_repair" if repairs else "valid"


def rescore(path: Path, pages: dict[str, Page]) -> dict[str, Any]:
    """Offline (no API call): re-parse every recorded 200 response with the current
    parser and allowlist, and re-score it with the current normalization. Recorded
    responses are matched, in order, to the attempts that received a response."""
    data = json.loads(path.read_text())
    responses = [
        c["response"]
        for c in data["cached_outputs"]
        if c.get("status") == 200 and isinstance(c.get("response"), dict)
    ]
    received = [
        (i, row, a)
        for i, row in enumerate(data["results"])
        for a in row["attempts"]
        if "schema_valid" in a
    ]
    if len(received) != len(responses):
        raise SystemExit(f"{len(received)} attempts vs {len(responses)} recorded responses")
    out: dict[str, Any] = {"attempts": [], "first_attempt": {}}
    for (i, row, attempt), response in zip(received, responses, strict=True):
        page = pages[row["page"]]
        parsed = parse_output(_response_text(response), PAGE_SCHEMAS[page.doc_type])
        status = output_status(parsed.ok, parsed.repairs)
        item: dict[str, Any] = {
            "result_index": i,
            "page": row["page"],
            "model": row["model"],
            "attempt": row["attempts"].index(attempt) + 1,
            "recorded_status": "valid" if attempt["schema_valid"] else "invalid",
            "status_now": status,
            "repairs": parsed.repairs,
        }
        if parsed.ok and parsed.value is not None:
            values = {f.field_path: (f.value, f.excerpt) for f in flatten(parsed.value)}
            item["score"] = score(page, values)
        out["attempts"].append(item)
        if item["attempt"] == 1:
            counts = out["first_attempt"].setdefault(
                row["model"], {"valid": 0, "valid_after_repair": 0, "invalid": 0}
            )
            counts[status] += 1
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", action="store_true", help="print the plan only (default)")
    parser.add_argument("--run", action="store_true", help="make live calls (approved caps)")
    parser.add_argument("--out", type=Path, default=Path("feasibility-outputs.json"))
    parser.add_argument(
        "--rescore", type=Path, help="offline: re-parse and re-score a recorded outputs file"
    )
    args = parser.parse_args()
    if args.rescore:
        with tempfile.TemporaryDirectory() as tmp:
            result = rescore(args.rescore, build_pages(Path(tmp)))
        print(json.dumps(result["first_attempt"], indent=2))
        for item in result["attempts"]:
            if item["status_now"] != item["recorded_status"]:
                print(json.dumps(item))
        text = args.rescore.read_text()
        if "rescored_after_repair_allowlist" in json.loads(text):
            raise SystemExit("already rescored; nothing written")
        # Append the one key without re-serializing (keeps the recorded file byte-identical).
        block = json.dumps(result, indent=2).replace("\n", "\n  ")
        body = text.rstrip().removesuffix("}").rstrip()
        args.rescore.write_text(f'{body},\n  "rescored_after_repair_allowlist": {block}\n}}')
        print(f"updated {args.rescore} (no API call made)")
        return 0
    settings = Settings()
    print(f"GEMINI_API_KEY present: {'yes' if settings.gemini_api_key else 'no'}")
    with tempfile.TemporaryDirectory() as tmp:
        pages = build_pages(Path(tmp))
        code = print_plan(pages, settings)
        if code or not args.run:
            return code
        return run(pages, settings, args.out)


if __name__ == "__main__":
    sys.exit(main())
