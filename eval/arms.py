"""Evaluation arms (pre-registration §5 to §7).

- A, G: the production workflow (upload checks, page text, classification, page-scoped
  extraction with bounded retry, normalization, validation, reconciliation, exceptions),
  driven job by job like the worker, with the gateway in evaluation mode (fixed model, no
  fallback, cache first, throttled to the per-model limits).
- A-V, A-R: computed from A without model calls (A-V drops the validation-owned keys;
  A-R uses only A's cached first attempts).
- A-P: one whole-document extraction request per document.
- C: one checker request per bundle on A's normalized fields (plus at most 2 retries).

Every arm writes one JSON result per bundle (resumable: a bundle with a result is skipped)
and keeps its own SQLite database under eval/runs/<run_id>/<arm>/.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sqlalchemy import select

from cargomind.adapters.model.base import ChatRequest, ImagePart, ModelAdapter
from cargomind.config import Settings
from cargomind.db.enums import DetectedFileType, FieldKind, JobStatus, ModelCallStatus
from cargomind.db.models import (
    Document,
    ExtractedField,
    ModelCall,
    ProcessingJob,
    ResponseCache,
    Shipment,
)
from cargomind.pipeline.output import parse_output
from cargomind.pipeline.prompts import extraction_image_v1, extraction_v1
from cargomind.pipeline.prompts.data_block import DelimiterCollisionError
from cargomind.pipeline.schemas import PAGE_SCHEMAS, SCHEMA_VERSION, json_schema, schema_name
from cargomind.pipeline.types import DocType
from cargomind.services import ingestion, model_versions, queue, results
from cargomind.services.job_outcomes import JobContext, Paused, Succeeded
from cargomind.services.model_gateway import (
    AttemptFailed,
    CallContext,
    ModelGateway,
    NonRetryable,
    PauseJob,
)
from cargomind.services.processing import PipelineHandler, _Doc
from cargomind.services.results import FlatValue, Provenance, flatten
from cargomind.services.versions import PIPELINE_VERSION
from eval import guard, prompts
from eval.keys import RULE_TO_KEY, Key
from eval.oracle import compare, load_truth, truth_keys
from eval.pagetext import PageText
from eval.workspace import DocInput, Scored, Workspace

VALIDATION_TYPES = {kind for kind, _ in RULE_TO_KEY.values()}


class RunPausedError(Exception):
    """A model arm paused (daily quota, version change, budget); resume with the same run."""

    def __init__(self, arm: str, reason: str, resume_at: str | None) -> None:
        super().__init__(f"{arm}: paused ({reason}), resume at {resume_at or 'manual'}")
        self.reason, self.resume_at = reason, resume_at


class MixedVersionsError(Exception):
    """The evaluation refuses to mix model versions within a run."""


@dataclass
class ArmContext:
    run_dir: Path
    split: str
    folders: list[Path]
    settings: Settings  # base settings (model IDs, versions, limits, tolerances)
    adapter: ModelAdapter | None = None
    models_list: Callable[[], list[dict[str, Any]] | None] | None = None
    ocr_engine: Any = None  # tests may inject; default production Tesseract
    heldout_unlock: str | None = None  # full manifest SHA-256; never set in Phase 4b

    def __post_init__(self) -> None:
        guard.require_unlock(self.folders, self.heldout_unlock)

    def arm_dir(self, arm: str) -> Path:
        path = self.run_dir / arm
        (path / "bundles").mkdir(parents=True, exist_ok=True)
        return path

    def workspace(self, arm: str, **overrides: Any) -> Workspace:
        root = self.arm_dir(arm)
        settings = self.settings.model_copy(
            update={
                "data_dir": root / "data",
                "database_url": f"sqlite:///{root / 'eval.db'}",
                "worker_enabled": False,
                **overrides,
            }
        )
        return Workspace(settings)


def _result_path(ctx: ArmContext, arm: str, bundle_id: str) -> Path:
    return ctx.arm_dir(arm) / "bundles" / f"{bundle_id}.json"


def _done(ctx: ArmContext, arm: str, bundle_id: str) -> bool:
    return _result_path(ctx, arm, bundle_id).exists()


def _write(
    ctx: ArmContext, arm: str, truth: dict[str, Any], predicted: set[Key], extra: dict[str, Any]
) -> dict[str, Any]:
    score = compare(predicted, truth_keys(truth))
    row = {
        "arm": arm,
        "bundle_id": truth["bundle_id"],
        "categories": truth["categories"],
        "tp": score.tp,
        "fp": score.fp,
        "fn": score.fn,
        "predicted": sorted([k[0], k[1], list(k[2])] for k in predicted),
        **extra,
    }
    _result_path(ctx, arm, truth["bundle_id"]).write_text(json.dumps(row, indent=1, sort_keys=True))
    return row


def _scored_extra(s: Scored) -> dict[str, Any]:
    return {
        "exceptions": s.exceptions,
        "needs_review": s.needs_review,
        "reconciliation_results": s.reconciliation_results,
        "fields": s.fields,
        "uncertain_fields": s.uncertain_fields,
        "excerpt_verified": s.excerpt_verified,
        "shipment_id": s.shipment_id,
        "documents": s.by_doc_db_id,
    }


def check_versions(ctx: ArmContext, model: str) -> list[dict[str, Any]] | None:
    """Evaluation start: listed-version check for the arm's model (ADR 0028)."""
    models = ctx.models_list() if ctx.models_list else None
    model_versions.check_for_evaluation(ctx.settings, models, [model])
    return models


def _assert_one_version(ws: Workspace, model: str) -> str | None:
    with ws.container.session() as s:
        versions = set(
            s.scalars(
                select(ModelCall.model_version).where(
                    ModelCall.model == model, ModelCall.status == ModelCallStatus.succeeded
                )
            )
        )
    if len(versions) > 1:
        raise MixedVersionsError(f"{model}: versions {sorted(versions)} within one run")
    return next(iter(versions), None)


# --- A and G: the production workflow -------------------------------------------------------


def _ingest(ws: Workspace, shipment_id: str, path: Path) -> str:
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    with ws.container.session() as s:
        existing = s.scalar(
            select(Document.id).where(Document.shipment_id == shipment_id, Document.sha256 == sha)
        )
        if existing is not None:
            return existing
        sink = ingestion.UploadSink(ws.container.storage, ws.settings.max_upload_bytes)
        sink.write(path.read_bytes())
        doc = ingestion.ingest(s, ws.settings, ws.container.storage, shipment_id, sink, path.name)
        return str(doc["id"])


def _shipment(ws: Workspace, bundle_id: str) -> str:
    with ws.container.session() as s:
        existing = s.scalar(select(Shipment.id).where(Shipment.name == bundle_id))
    return existing if existing is not None else ws.new_shipment(bundle_id)


def _drain(ws: Workspace, handler: PipelineHandler, arm: str) -> None:
    """Process queued jobs like the worker; stop the run on a pause (resumable)."""
    with ws.container.session() as s:
        for reason in {
            r
            for r in s.scalars(
                select(ProcessingJob.pause_reason).where(ProcessingJob.status == JobStatus.paused)
            )
            if r
        }:
            queue.requeue_paused(s, reason)
    while True:
        with ws.container.session() as s:
            claimed = queue.claim_next(s)
        if claimed is None:
            return
        outcome = handler(JobContext(claimed.job_id, claimed.document_id, claimed.attempts))
        with ws.container.session() as s:
            if isinstance(outcome, Succeeded):
                queue.mark_succeeded(s, claimed.job_id, claimed.document_id)
            elif isinstance(outcome, Paused):
                queue.mark_paused(
                    s, claimed.job_id, claimed.document_id, outcome.reason, outcome.resume_at
                )
                raise RunPausedError(
                    arm, outcome.reason, str(outcome.resume_at) if outcome.resume_at else None
                )
            else:
                queue.mark_failed(s, claimed.job_id, claimed.document_id, outcome.error_code)


def run_workflow_arm(ctx: ArmContext, arm: str, model: str, route: str) -> list[dict[str, Any]]:
    """A (primary, route image) or G (second model, route chosen per stopping rule)."""
    assert ctx.adapter is not None  # noqa: S101
    models = check_versions(ctx, model)
    ws = ctx.workspace(arm, page_image_route=route)
    gateway = ModelGateway(ctx.adapter, ws.settings, ws.container.session_factory)
    gateway.blocked = (
        model_versions.blocked_models(ws.settings, models) if models is not None else {}
    )
    handler = PipelineHandler(
        ws.container,
        lambda: gateway,
        ocr_engine=ctx.ocr_engine,
        call_mode="evaluation",
        model_id=model,
    )
    rows = []
    for folder in ctx.folders:
        truth = load_truth(folder)
        if _done(ctx, arm, truth["bundle_id"]):
            rows.append(json.loads(_result_path(ctx, arm, truth["bundle_id"]).read_text()))
            continue
        shipment_id = _shipment(ws, truth["bundle_id"])
        names = {
            _ingest(ws, shipment_id, folder / d["file"]): d["doc_id"] for d in truth["documents"]
        }
        _drain(ws, handler, arm)
        version = _assert_one_version(ws, model)
        scored = ws.score(truth["bundle_id"], shipment_id, names)
        rows.append(
            _write(
                ctx,
                arm,
                truth,
                scored.predicted,
                {**_scored_extra(scored), "model": model, "model_version": version},
            )
        )
    return rows


# --- A-V and A-R: from A, no model calls ---------------------------------------------------


def run_no_validation(ctx: ArmContext) -> list[dict[str, Any]]:
    rows = []
    for folder in ctx.folders:
        truth = load_truth(folder)
        a = json.loads(_result_path(ctx, "A", truth["bundle_id"]).read_text())
        kept = {(k[0], k[1], tuple(k[2])) for k in a["predicted"] if k[0] not in VALIDATION_TYPES}
        rows.append(_write(ctx, "A-V", truth, kept, {"from_arm": "A"}))
    return rows


def run_no_retry(ctx: ArmContext, model: str) -> list[dict[str, Any]]:
    a_ws = ctx.workspace("A")
    out_ws = ctx.workspace("A-R")
    prov = Provenance(
        ctx.adapter.provider if ctx.adapter else "unknown",
        model,
        "from-cache",
        "first-attempt",
        PIPELINE_VERSION,
        1,
    )
    rows = []
    for folder in ctx.folders:
        truth = load_truth(folder)
        if _done(ctx, "A-R", truth["bundle_id"]):
            rows.append(json.loads(_result_path(ctx, "A-R", truth["bundle_id"]).read_text()))
            continue
        docs = []
        with a_ws.container.session() as s:
            shipment_id = s.scalar(select(Shipment.id).where(Shipment.name == truth["bundle_id"]))
            for d in truth["documents"]:
                path = folder / d["file"]
                sha = hashlib.sha256(path.read_bytes()).hexdigest()
                row = s.scalar(
                    select(Document).where(
                        Document.shipment_id == shipment_id, Document.sha256 == sha
                    )
                )
                assert row is not None  # noqa: S101 - A must have run first
                pages = results.load_pages(s, row.id) or []
                doc_type = DocType(row.doc_type.value) if row.doc_type else DocType.other_unknown
                values: list[list[FlatValue]] = []
                for page in range(1, len(pages) + 1):
                    first = s.scalar(
                        select(ResponseCache.content).where(
                            ResponseCache.document_sha256 == sha,
                            ResponseCache.page == page,
                            ResponseCache.attempt == 1,
                            ResponseCache.model == model,
                            ResponseCache.prompt_version.in_(
                                [extraction_v1.PROMPT_VERSION, extraction_image_v1.PROMPT_VERSION]
                            ),
                        )
                    )
                    parsed = (
                        parse_output(first, PAGE_SCHEMAS[doc_type])
                        if first and doc_type in PAGE_SCHEMAS
                        else None
                    )
                    values.append(
                        flatten(parsed.value) if parsed and parsed.ok and parsed.value else []
                    )
                verify = [t if src != "unavailable" else None for t, src in pages]
                docs.append(DocInput(d["doc_id"], doc_type.value, path, values, verify))
        scored = out_ws.score_values(truth["bundle_id"], docs, prov)
        rows.append(
            _write(ctx, "A-R", truth, scored.predicted, {**_scored_extra(scored), "from_arm": "A"})
        )
    return rows


# --- A-P: whole-document prompts ----------------------------------------------------------


def _nonce() -> str:
    return secrets.token_hex(16)


def _assign_pages(values: list[FlatValue], page_texts: list[str]) -> list[list[FlatValue]]:
    """Cite each value on the first page whose text contains its excerpt (else page 1);
    line items are re-indexed per page."""
    pages: list[list[FlatValue]] = [[] for _ in page_texts]
    lines: dict[int, list[FlatValue]] = {}
    for v in values:
        if v.field_path.startswith("line_items["):
            lines.setdefault(int(v.field_path.split("[")[1].split("]")[0]), []).append(v)
            continue
        pages[_page_of(v, page_texts)].append(v)
    counters = [0 for _ in page_texts]
    for _, group in sorted(lines.items()):
        anchor = next(
            (v for v in group if v.field_path.endswith(".description") and v.value), group[0]
        )
        p = _page_of(anchor, page_texts)
        for v in group:
            leaf = v.field_path.split(".", 1)[1]
            pages[p].append(replace(v, field_path=f"line_items[{counters[p]}].{leaf}"))
        counters[p] += 1
    return pages


def _page_of(v: FlatValue, page_texts: list[str]) -> int:
    if v.excerpt:
        for i, text in enumerate(page_texts):
            if v.excerpt in text:
                return i
    return 0


def run_whole_document(ctx: ArmContext, model: str) -> list[dict[str, Any]]:
    assert ctx.adapter is not None  # noqa: S101
    models = check_versions(ctx, model)
    ws = ctx.workspace("A-P", page_image_route="image")
    a_ws = ctx.workspace("A")
    gateway = ModelGateway(ctx.adapter, ws.settings, ws.container.session_factory)
    gateway.blocked = (
        model_versions.blocked_models(ws.settings, models) if models is not None else {}
    )
    pagetext = PageText(ws)
    handler = PipelineHandler(ws.container, lambda: None, ocr_engine=ctx.ocr_engine)
    prov = Provenance(
        ctx.adapter.provider, model, "", prompts.WHOLE_PROMPT_VERSION, PIPELINE_VERSION, 1
    )
    rows = []
    for folder in ctx.folders:
        truth = load_truth(folder)
        if _done(ctx, "A-P", truth["bundle_id"]):
            rows.append(json.loads(_result_path(ctx, "A-P", truth["bundle_id"]).read_text()))
            continue
        docs = []
        for d in truth["documents"]:
            path = folder / d["file"]
            data = path.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            with a_ws.container.session() as s:  # classification exactly as in A
                row = s.scalar(
                    select(Document)
                    .where(Document.sha256 == sha, Document.original_filename == path.name)
                    .limit(1)
                )
            doc_type = (
                DocType(row.doc_type.value)
                if row is not None and row.doc_type
                else DocType.other_unknown
            )
            pages = pagetext.read(path)
            texts = [t for t, _ in pages]
            verify = [t if src != "unavailable" else None for t, src in pages]
            values: list[FlatValue] = []
            if doc_type in PAGE_SCHEMAS:
                values = _whole_extract(
                    ctx, ws, gateway, handler, model, doc_type, path, sha, pages
                )
            docs.append(
                DocInput(
                    d["doc_id"],
                    doc_type.value,
                    path,
                    _assign_pages(values, [t or "" for t in texts]),
                    verify,
                )
            )
        version = _assert_one_version(ws, model)
        scored = ws.score_values(
            truth["bundle_id"], docs, replace(prov, model_version=version or "unknown")
        )
        rows.append(
            _write(
                ctx,
                "A-P",
                truth,
                scored.predicted,
                {**_scored_extra(scored), "model": model, "model_version": version},
            )
        )
    return rows


def _whole_extract(
    ctx: ArmContext,
    ws: Workspace,
    gateway: ModelGateway,
    handler: PipelineHandler,
    model: str,
    doc_type: DocType,
    path: Path,
    sha: str,
    pages: list[tuple[str, str]],
) -> list[FlatValue]:
    use_image = any(src != "text_layer" for _, src in pages)
    model_cls = PAGE_SCHEMAS[doc_type]
    images: tuple[ImagePart, ...] = ()
    if use_image:
        doc = _Doc(sha, sha, path, DetectedFileType.pdf)
        handler._images = {}
        images = tuple(handler._page_image(doc, i) for i in range(len(pages)))
        handler._images = {}
    for attempt in range(1, ws.settings.budget_attempts_per_page + 1):
        if use_image:
            messages = prompts.whole_image_messages(doc_type, len(pages))
            version = prompts.WHOLE_IMAGE_PROMPT_VERSION
        else:
            messages = _with_nonce(
                lambda n: prompts.whole_text_messages(doc_type, [t for t, _ in pages], n)
            )
            version = prompts.WHOLE_PROMPT_VERSION
        request = ChatRequest(
            messages=messages,
            schema_name=schema_name(doc_type),
            json_schema=json_schema(model_cls),
            temperature=ws.settings.model_temperature,
            max_output_tokens=ws.settings.model_max_output_tokens,
            images=images,
        )
        call = CallContext(
            None,
            None,
            None,
            version,
            SCHEMA_VERSION,
            sha,
            attempt,
            mode="evaluation",
            model_id=model,
        )
        try:
            result = gateway.chat(request, call)
        except AttemptFailed:
            continue
        except NonRetryable:
            return []
        except PauseJob as pause:
            raise RunPausedError(
                "A-P", pause.reason, str(pause.resume_at) if pause.resume_at else None
            ) from pause
        parsed = parse_output(result.content, model_cls)
        if parsed.ok and parsed.value is not None:
            return flatten(parsed.value)
    return []


def _with_nonce(build: Callable[[str], list[dict[str, str]]]) -> list[dict[str, str]]:
    for _ in range(3):
        try:
            return build(_nonce())
        except DelimiterCollisionError:
            continue
    raise RuntimeError("delimiter collision")


# --- C: LLM as checker -------------------------------------------------------------------


def checker_input(a_ws: Workspace, truth: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    """A's normalized fields for the bundle (no raw document text)."""
    docs: dict[str, Any] = {}
    with a_ws.container.session() as s:
        for db_id, doc_id in names.items():
            row = s.get(Document, db_id)
            assert row is not None  # noqa: S101
            fields = s.scalars(
                select(ExtractedField)
                .where(
                    ExtractedField.document_id == db_id,
                    ExtractedField.kind == FieldKind.extracted,
                    ExtractedField.raw_value.is_not(None),
                )
                .order_by(ExtractedField.page_number, ExtractedField.field_path)
            ).all()
            docs[doc_id] = {
                "doc_type": row.doc_type.value if row.doc_type else "other_unknown",
                "fields": [
                    {
                        "page": f.page_number,
                        "field": f.field_path,
                        "value": f.normalized_value,
                        "uncertain": f.uncertain,
                    }
                    for f in fields
                ],
            }
    return {"shipment_reference": opaque_id(truth["bundle_id"]), "documents": docs}


def opaque_id(bundle_id: str) -> str:
    """The reference sent in prompts: a hash that does not encode split, category, template
    family or discrepancy type (the manifest keeps the real bundle IDs)."""
    return "s-" + hashlib.sha256(f"cargomind-eval-opaque:{bundle_id}".encode()).hexdigest()[:12]


def run_checker(ctx: ArmContext, model: str) -> list[dict[str, Any]]:
    assert ctx.adapter is not None  # noqa: S101
    models = check_versions(ctx, model)
    ws = ctx.workspace("C")
    a_ws = ctx.workspace("A")
    gateway = ModelGateway(ctx.adapter, ws.settings, ws.container.session_factory)
    gateway.blocked = (
        model_versions.blocked_models(ws.settings, models) if models is not None else {}
    )
    s_ = ws.settings
    rows = []
    for folder in ctx.folders:
        truth = load_truth(folder)
        if _done(ctx, "C", truth["bundle_id"]):
            rows.append(json.loads(_result_path(ctx, "C", truth["bundle_id"]).read_text()))
            continue
        a = json.loads(_result_path(ctx, "A", truth["bundle_id"]).read_text())
        payload = checker_input(a_ws, truth, a["documents"])
        bundle_sha = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        doc_ids = {d["doc_id"] for d in truth["documents"]}
        predicted: set[Key] = set()
        valid = False
        for attempt in range(1, 4):  # 1 call + at most 2 retries on schema failure
            request = ChatRequest(
                messages=_with_nonce(
                    lambda n, p=payload: prompts.checker_messages(  # type: ignore[misc]
                        p,
                        n,
                        str(s_.validation_line_tolerance),
                        str(s_.validation_total_tolerance_per_line),
                        f"{s_.reconciliation_weight_relative_tolerance:%}",
                    )
                ),
                schema_name="shipment_discrepancies",
                json_schema=prompts.CheckerAnswer.model_json_schema(),
                temperature=s_.model_temperature,
                max_output_tokens=s_.model_max_output_tokens,
            )
            call = CallContext(
                None,
                None,
                None,
                prompts.CHECKER_PROMPT_VERSION,
                prompts.CHECKER_SCHEMA_VERSION,
                bundle_sha,
                attempt,
                mode="evaluation",
                model_id=model,
            )
            try:
                result = gateway.chat(request, call)
            except AttemptFailed:
                continue
            except NonRetryable:
                break
            except PauseJob as pause:
                raise RunPausedError(
                    "C", pause.reason, str(pause.resume_at) if pause.resume_at else None
                ) from pause
            parsed = parse_output(result.content, prompts.CheckerAnswer)
            if parsed.ok and isinstance(parsed.value, prompts.CheckerAnswer):
                valid = True
                for item in parsed.value.discrepancies:
                    ids = tuple(sorted(set(item.document_ids)))
                    if ids and set(ids) <= doc_ids:
                        predicted.add((item.type.value, item.canonical_field, ids))
                break
        version = _assert_one_version(ws, model)
        rows.append(
            _write(
                ctx,
                "C",
                truth,
                predicted,
                {"schema_valid": valid, "model": model, "model_version": version},
            )
        )
    return rows


def run_baseline(ctx: ArmContext) -> list[dict[str, Any]]:
    from eval import baseline

    ws = ctx.workspace("B")
    pagetext = PageText(ws)
    rows = []
    for folder in ctx.folders:
        truth = load_truth(folder)
        if _done(ctx, "B", truth["bundle_id"]):
            rows.append(json.loads(_result_path(ctx, "B", truth["bundle_id"]).read_text()))
            continue
        scored = ws.score_values(
            truth["bundle_id"],
            baseline.bundle_inputs(folder, truth, pagetext),
            baseline.BASELINE_PROV,
        )
        rows.append(_write(ctx, "B", truth, scored.predicted, _scored_extra(scored)))
    return rows
