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
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from cargomind.adapters.model.base import (
    OUTPUT_TRUNCATED,
    ChatRequest,
    ImagePart,
    ModelAdapter,
    is_truncated,
)
from cargomind.adapters.model.base import (
    TRUNCATED_FINISH_REASONS as TRUNCATED,
)
from cargomind.config import Settings
from cargomind.db.enums import (
    DetectedFileType,
    ExceptionSourceType,
    FieldKind,
    JobStatus,
    ModelCallStatus,
)
from cargomind.db.models import (
    Document,
    ExtractedField,
    ModelCall,
    ProcessingJob,
    ResponseCache,
    Shipment,
    ShipmentException,
)
from cargomind.pipeline.output import parse_output
from cargomind.pipeline.prompts import extraction_image_v2, extraction_v2
from cargomind.pipeline.prompts.data_block import DelimiterCollisionError
from cargomind.pipeline.schemas import PAGE_SCHEMAS, SCHEMA_VERSION, json_schema, schema_name
from cargomind.pipeline.types import DocType
from cargomind.services import ingestion, model_versions, queue, results
from cargomind.services.circuit_breaker import CircuitBreaker
from cargomind.services.job_outcomes import JobContext, Paused, Succeeded
from cargomind.services.model_gateway import (
    MODEL_UNAVAILABLE,
    AttemptFailed,
    CallContext,
    ModelGateway,
    NonRetryable,
    PauseJob,
)
from cargomind.services.processing import PipelineHandler, _Doc
from cargomind.services.results import FlatValue, Provenance, flatten
from cargomind.services.usage_ledger import UsageLedger, evaluation_source
from cargomind.services.versions import PIPELINE_VERSION
from eval import guard, prompts
from eval.keys import RULE_TO_KEY, Key
from eval.oracle import compare, load_truth, truth_keys
from eval.pagetext import PageText
from eval.workspace import DocInput, Scored, Workspace

VALIDATION_TYPES = {kind for kind, _ in RULE_TO_KEY.values()}

#: Output-token limit for every evaluation model request (a1, dev pass 2: at 2,048 every
#: invalid answer was cut off at the limit). Pinned here, not read from .env, so a run's
#: generation settings are part of the code that the pre-registration freezes.
EVAL_MAX_OUTPUT_TOKENS = 8192

#: Output-token limit for whole-document (A-P) requests only (Phase 4c, pre-registration
#: §14): dev pass 3's largest A-P answer used 7,135 of 8,192 tokens (87%), and a held-out
#: document can be longer. A, A-R and C keep EVAL_MAX_OUTPUT_TOKENS. Within the model's
#: listed outputTokenLimit (65,536 for gemini-3.5-flash-lite, models.list 2026-11-16).
EVAL_MAX_OUTPUT_TOKENS_WHOLE_DOCUMENT = 16384


#: Request timeout for every evaluation request: answers may now be up to 8,192 tokens.
EVAL_TIMEOUT_SECONDS = 120.0

NO_USABLE_FIRST_ATTEMPT = "A-R: the first attempt gave no usable answer"
NO_USABLE_WHOLE_ANSWER = "A-P: the whole-document request gave no usable answer"


#: Every other setting that can change an evaluation prediction, frozen with the
#: pre-registration (prereg-freeze-v1, §15). Pinned here, not read from .env, so an
#: environment override can never change a held-out result. Equal to the app defaults.
EVAL_FROZEN_SETTINGS: dict[str, Any] = {
    "model_temperature": 0.0,
    "gemini_primary_thinking": "MINIMAL",
    "budget_classification_calls_per_document": 1,
    "budget_attempts_per_page": 3,
    "budget_hard_cap_per_document": 40,
    "page_image_route": "image",
    "render_dpi": 150,
    "min_text_layer_chars": 20,
    "validation_line_tolerance": Decimal("0.01"),
    "validation_total_tolerance_per_line": Decimal("0.01"),
    "reconciliation_weight_relative_tolerance": Decimal("0.005"),
}

#: The frozen primary model (pre-registration §15): stable ID, the version verified live
#: and the dated version listed by models.list. A live run refuses any other.
FROZEN_PRIMARY_MODEL = {
    "id": "gemini-3.5-flash-lite",
    "verified_version": "gemini-3.5-flash-lite",
    "listed_version": "3.5-flash-lite-07-2026",
}


class FrozenModelMismatchError(Exception):
    """The configured primary model differs from the frozen one: do not run; ask."""


def pin_generation(settings: Settings) -> Settings:
    """The evaluation's generation, request and pipeline settings, whatever the environment
    says."""
    return settings.model_copy(
        update={
            "model_max_output_tokens": EVAL_MAX_OUTPUT_TOKENS,
            "model_timeout_seconds": EVAL_TIMEOUT_SECONDS,
            **EVAL_FROZEN_SETTINGS,
        }
    )


def check_frozen_model(settings: Settings) -> None:
    """Refuse a live run whose configured primary model is not the frozen one. The listed
    version seen at run start is checked separately (model_versions.check_for_evaluation)."""
    configured = {
        "id": settings.gemini_primary_model,
        "verified_version": settings.gemini_primary_verified_version,
        "listed_version": settings.gemini_primary_listed_version,
    }
    if configured != FROZEN_PRIMARY_MODEL:
        raise FrozenModelMismatchError(
            f"configured primary model {configured} differs from the frozen "
            f"{FROZEN_PRIMARY_MODEL}; do not run: stop, ask, and log the decision as a deviation"
        )


class RunPausedError(Exception):
    """A model arm paused (daily quota, version change, budget); resume with the same run."""

    def __init__(self, arm: str, reason: str, resume_at: str | None) -> None:
        super().__init__(f"{arm}: paused ({reason}), resume at {resume_at or 'manual'}")
        self.reason, self.resume_at = reason, resume_at


class BreakerLimitError(Exception):
    """A model's circuit breaker opened more than the allowed number of times in a row."""

    def __init__(self, model: str, count: int) -> None:
        super().__init__(f"{model}: circuit breaker opened {count} times in a row; giving up")
        self.model = model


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
    #: Shared by every arm's gateway so a model's 5xx history spans arms.
    breaker: CircuitBreaker | None = None
    max_consecutive_pauses: int = 6
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    #: Progress and pause reporting (the runner prints and records them).
    progress: Callable[[str], None] | None = None
    on_pause: Callable[[dict[str, Any]], None] | None = None
    #: (arm, bundle ID, workspace, document DB IDs, total pages) of the bundle in progress.
    current: tuple[str, str, Workspace, list[str], int] | None = None
    last_done: int = -1

    def __post_init__(self) -> None:
        guard.require_unlock(self.folders, self.heldout_unlock)
        self.settings = pin_generation(self.settings)
        if self.breaker is None:
            s = self.settings
            self.breaker = CircuitBreaker(
                s.model_breaker_window,
                s.model_breaker_threshold,
                s.model_breaker_cooldown_seconds,
                self.now,
            )

    def say(self, message: str) -> None:
        if self.progress is not None:
            self.progress(message)

    def gateway(self, ws: Workspace) -> ModelGateway:
        assert self.adapter is not None  # noqa: S101
        # One shared usage ledger with the app (ADR 0041): this run's calls count against the
        # same per-model quota, labelled with the run ID.
        return ModelGateway(
            self.adapter,
            ws.settings,
            ws.container.session_factory,
            now=self.now,
            breaker=self.breaker,
            ledger=UsageLedger(self.settings.ledger_path),
            source=evaluation_source(self.run_dir.name),
        )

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
                # The base ledger, not one inside the arm's data directory (ADR 0041).
                "usage_ledger_path": self.settings.ledger_path,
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
    ctx.say(f"{arm} {truth['bundle_id']} done: TP={score.tp} FP={score.fp} FN={score.fn}")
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


def wait_out(ctx: ArmContext, arm: str, model: str, resume_at: datetime | None) -> None:
    """A circuit-breaker pause: wait without sending requests, or give up after too many
    openings in a row."""
    assert ctx.breaker is not None  # noqa: S101
    count = ctx.breaker.consecutive.get(model, 0)
    event = {
        "arm": arm,
        "model": model,
        "consecutive": count,
        "paused_at": ctx.now().isoformat(),
        "resume_at": resume_at.isoformat() if resume_at else None,
    }
    if ctx.on_pause is not None:
        ctx.on_pause(event)
    if count > ctx.max_consecutive_pauses:
        raise BreakerLimitError(model, count)
    ctx.say(f"[pause] {arm} {model}: circuit open ({count} in a row) until {event['resume_at']}")
    if resume_at is not None:
        ctx.sleep(max(0.0, (resume_at - ctx.now()).total_seconds()))


#: Pauses with a known end that a run waits out instead of stopping: the circuit breaker
#: (counted, with the more-than-6-in-a-row limit), the provider's daily quota (resume after
#: the midnight Pacific reset) and a rate limit after its retries.
TIMED_PAUSES = {MODEL_UNAVAILABLE, "daily_quota_exhausted", "rate_limited"}


def wait_timed(
    ctx: ArmContext, arm: str, model: str, reason: str, resume_at: datetime | None
) -> None:
    """Wait out a timed pause without sending requests, or stop the arm if it has no end."""
    if reason == MODEL_UNAVAILABLE:
        wait_out(ctx, arm, model, resume_at)
        return
    if reason not in TIMED_PAUSES or resume_at is None:
        raise RunPausedError(arm, reason, str(resume_at) if resume_at else None)
    event = {
        "arm": arm,
        "model": model,
        "reason": reason,
        "paused_at": ctx.now().isoformat(),
        "resume_at": resume_at.isoformat(),
    }
    if ctx.on_pause is not None:
        ctx.on_pause(event)
    ctx.say(f"[pause] {arm} {model}: {reason} until {event['resume_at']}")
    ctx.sleep(max(0.0, (resume_at - ctx.now()).total_seconds()))


def chat_waiting(
    ctx: ArmContext,
    arm: str,
    model: str,
    gateway: ModelGateway,
    request: ChatRequest,
    call: CallContext,
) -> Any:
    """gateway.chat that waits out timed pauses (TIMED_PAUSES); other pauses stop the arm."""
    while True:
        try:
            return gateway.chat(request, call)
        except PauseJob as pause:
            wait_timed(ctx, arm, model, pause.reason, pause.resume_at)


def tick(ctx: ArmContext) -> None:
    """Called after every model request: print a line when a page of the bundle in
    progress has finished (fields saved, or the page failed)."""
    if ctx.current is None:
        return
    arm, bundle_id, ws, doc_ids, total = ctx.current
    with ws.container.session() as s:
        pages = s.execute(
            select(ExtractedField.document_id, ExtractedField.page_number)
            .where(ExtractedField.document_id.in_(doc_ids))
            .distinct()
        ).all()
        failed = s.scalar(
            select(func.count())
            .select_from(ShipmentException)
            .where(
                ShipmentException.document_id.in_(doc_ids),
                ShipmentException.source_type == ExceptionSourceType.page_extraction_failure,
            )
        )
    done = len(pages) + int(failed or 0)
    if done != ctx.last_done:
        ctx.last_done = done
        ctx.say(f"{arm} {bundle_id} pages {done}/{total}")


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


def _drain(ctx: ArmContext, ws: Workspace, handler: PipelineHandler, arm: str, model: str) -> None:
    """Process queued jobs like the worker. Circuit-breaker pauses are waited out; any
    other pause stops the arm (resumable)."""
    with ws.container.session() as s:
        queue.reset_stale_running(s)  # e.g. after an interrupted run, as at app start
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
                if outcome.reason in TIMED_PAUSES and (
                    outcome.reason == MODEL_UNAVAILABLE or outcome.resume_at is not None
                ):
                    s.commit()
                    wait_timed(ctx, arm, model, outcome.reason, outcome.resume_at)
                    with ws.container.session() as s2:
                        queue.requeue_paused(s2, outcome.reason)
                    continue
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
    gateway = ctx.gateway(ws)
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
        total = sum(d["pages"] for d in truth["documents"])
        ctx.current, ctx.last_done = (arm, truth["bundle_id"], ws, list(names), total), -1
        _drain(ctx, ws, handler, arm, model)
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
        if not _done(ctx, "A", truth["bundle_id"]):
            continue  # derived from A: only bundles A finished (incomplete otherwise)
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
    gateway = ctx.gateway(a_ws)
    s_ = a_ws.settings

    def first_attempt_keys(sha: str, page: int) -> list[str]:
        """Keys of A's first attempt for the page (text or image prompt) with A's own
        generation settings, so a response made with other settings is never used."""
        return [
            gateway.response_key(
                model,
                CallContext(None, None, page, version, SCHEMA_VERSION, sha, 1),
                s_.model_temperature,
                s_.model_max_output_tokens,
            )
            for version in (extraction_v2.PROMPT_VERSION, extraction_image_v2.PROMPT_VERSION)
        ]

    rows = []
    for folder in ctx.folders:
        truth = load_truth(folder)
        if _done(ctx, "A-R", truth["bundle_id"]):
            rows.append(json.loads(_result_path(ctx, "A-R", truth["bundle_id"]).read_text()))
            continue
        if not _done(ctx, "A", truth["bundle_id"]):
            continue  # needs A's results for this bundle (incomplete otherwise)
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
                failed: dict[int, str] = {}
                for page in range(1, len(pages) + 1):
                    cached = s.execute(
                        select(ResponseCache.content, ResponseCache.finish_reason).where(
                            ResponseCache.cache_key.in_(first_attempt_keys(sha, page))
                        )
                    ).first()
                    first = cached[0] if cached and cached[1] not in TRUNCATED else None
                    parsed = (
                        parse_output(first, PAGE_SCHEMAS[doc_type])
                        if first and doc_type in PAGE_SCHEMAS
                        else None
                    )
                    answer = parsed.value if parsed is not None and parsed.ok else None
                    values.append(flatten(answer) if answer is not None else [])
                    if doc_type in PAGE_SCHEMAS and answer is None:
                        # As in A with a budget of one attempt: the page failed.
                        failed[page] = NO_USABLE_FIRST_ATTEMPT
                verify = [t if src != "unavailable" else None for t, src in pages]
                docs.append(DocInput(d["doc_id"], doc_type.value, path, values, verify, failed))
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
    gateway = ctx.gateway(ws)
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
        if not _done(ctx, "A", truth["bundle_id"]):
            continue  # needs A's results for this bundle (incomplete otherwise)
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
            failed: dict[int, str] = {}
            if doc_type in PAGE_SCHEMAS:
                answer = _whole_extract(
                    ctx, ws, gateway, handler, model, doc_type, path, sha, pages
                )
                if answer is None:  # no usable answer: every page failed, as in A
                    failed = {p: NO_USABLE_WHOLE_ANSWER for p in range(1, len(pages) + 1)}
                values = answer or []
            docs.append(
                DocInput(
                    d["doc_id"],
                    doc_type.value,
                    path,
                    _assign_pages(values, [t or "" for t in texts]),
                    verify,
                    failed,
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
) -> list[FlatValue] | None:
    """The document's values, or None if no attempt gave a usable answer."""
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
            max_output_tokens=EVAL_MAX_OUTPUT_TOKENS_WHOLE_DOCUMENT,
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
            result = chat_waiting(ctx, "A-P", model, gateway, request, call)
        except AttemptFailed:
            continue
        except NonRetryable:
            return None
        if is_truncated(result):  # a1: not accepted, not retried with the same settings
            _mark_output(ws, result.model_call_id, False, [], OUTPUT_TRUNCATED)
            return None
        parsed = parse_output(result.content, model_cls)
        _mark_output(ws, result.model_call_id, parsed.ok, parsed.repairs)
        if parsed.ok and parsed.value is not None:
            return flatten(parsed.value)
    return None


def _mark_output(
    ws: Workspace,
    model_call_id: str | None,
    ok: bool,
    repairs: list[str],
    error: str | None = None,
) -> None:
    """Record on the model call whether its answer was schema-valid (B6, dev pass 1)."""
    with ws.container.session() as s:
        results.mark_output(s, model_call_id, results.output_status(ok, repairs), error)
        s.commit()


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
    gateway = ctx.gateway(ws)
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
        if not _done(ctx, "A", truth["bundle_id"]):
            continue  # needs A's results for this bundle (incomplete otherwise)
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
                result = chat_waiting(ctx, "C", model, gateway, request, call)
            except AttemptFailed:
                continue
            except NonRetryable:
                break
            if is_truncated(result):  # a1: not accepted, not retried with the same settings
                _mark_output(ws, result.model_call_id, False, [], OUTPUT_TRUNCATED)
                break
            parsed = parse_output(result.content, prompts.CheckerAnswer)
            _mark_output(ws, result.model_call_id, parsed.ok, parsed.repairs)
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
