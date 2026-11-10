"""Pipeline job handler (replaces the Phase 2 handler).

Flow per document: text (PDF text layer in the sandbox; OCR via the model gateway
for pages without one) → rule classification (model only if inconclusive) →
page-scoped extraction with bounded retries (ADR 0008, 0014) → finalize
(normalize, validate, reconcile, exceptions).

- No model configured and the document needs one → pause `model_unconfigured`.
  Nothing is written (AC-18).
- Gateway pauses (rate limit, quota, budget, auth) → job pauses; pages already
  completed are kept and skipped on resume.
- A page whose budget runs out → `extraction_failed` exception (Medium, AC-69); no
  value is guessed.
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select

from cargomind.adapters.model.base import ChatRequest
from cargomind.adapters.uploads.sandbox import run_sandboxed
from cargomind.db.enums import (
    ClassificationMethod,
    DetectedFileType,
    DocumentType,
    ModelCallStatus,
    PageTextSource,
)
from cargomind.db.models import Document, ModelCall, ProcessingJob
from cargomind.logging_config import log_event
from cargomind.pipeline import budget as budget_rules
from cargomind.pipeline import exceptions as exc_rules
from cargomind.pipeline.classification import RULES_VERSION as CLS_RULES_VERSION
from cargomind.pipeline.classification import classify
from cargomind.pipeline.output import parse_output
from cargomind.pipeline.prompts import classification_v1, extraction_v1
from cargomind.pipeline.prompts.data_block import DelimiterCollisionError
from cargomind.pipeline.reconciliation import ReconciliationConfig
from cargomind.pipeline.schemas import (
    PAGE_SCHEMAS,
    ClassificationAnswer,
    json_schema,
    schema_name,
)
from cargomind.pipeline.types import DocType
from cargomind.pipeline.validation import ValidationConfig
from cargomind.services import audit, results
from cargomind.services.container import Container
from cargomind.services.job_outcomes import Failed, JobContext, Outcome, Paused, Succeeded
from cargomind.services.model_gateway import AttemptFailed, CallContext, ModelGateway, PauseJob
from cargomind.services.versions import PIPELINE_VERSION

logger = logging.getLogger(__name__)

MODEL_UNCONFIGURED = "model_unconfigured"
MEDIA_TYPES = {
    DetectedFileType.pdf: "application/pdf",
    DetectedFileType.png: "image/png",
    DetectedFileType.jpeg: "image/jpeg",
}
_TEXT_FAILURES = {
    "encrypted": "unreadable_pdf",
    "malformed": "unreadable_pdf",
    "decompression_limit": "decompression_limit_exceeded",
}

GatewayFactory = Callable[[], ModelGateway | None]


class _Pause(Exception):  # noqa: N818 - internal control flow: pause without resume time
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _Fail(Exception):  # noqa: N818 - internal control flow: fail the job
    def __init__(self, error_code: str) -> None:
        super().__init__(error_code)
        self.error_code = error_code


class PipelineHandler:
    def __init__(
        self,
        container: Container,
        gateway_factory: GatewayFactory,
        nonce: Callable[[], str] = lambda: secrets.token_hex(16),
    ) -> None:
        self.container = container
        self.gateway_factory = gateway_factory
        self.nonce = nonce
        self._since: datetime | None = None
        s = container.settings
        self.policy = budget_rules.BudgetPolicy(
            s.budget_classification_calls_per_document,
            s.budget_attempts_per_page,
            s.budget_hard_cap_per_document,
        )
        self.vcfg = ValidationConfig(
            s.validation_line_tolerance, s.validation_total_tolerance_per_line
        )
        self.rcfg = ReconciliationConfig(s.reconciliation_weight_relative_tolerance)

    def __call__(self, ctx: JobContext) -> Outcome:
        try:
            return self._run(ctx)
        except PauseJob as pause:
            return Paused(pause.reason, pause.resume_at)
        except _Pause as pause:
            return Paused(pause.reason, None)
        except _Fail as fail:
            return Failed(fail.error_code)

    # --- steps ---

    def _run(self, ctx: JobContext) -> Outcome:
        with self.container.session() as session:
            doc = session.get(Document, ctx.document_id)
            job = session.get(ProcessingJob, ctx.job_id)
            if doc is None or job is None:
                return Failed("document_missing")
            stored_name, detected = doc.stored_name, doc.detected_type
            force_ocr = job.force_ocr
            # A reprocess extracts every page again; only work from this run counts as done.
            self._since = job.created_at if job.reprocess else None
            stored = results.load_pages(session, ctx.document_id)
        path = self.container.storage.path_for(stored_name)
        gateway = self.gateway_factory()

        if stored is not None and not force_ocr:
            pages = [text for text, _ in stored]  # reuse: no repeated OCR (AC-72)
        else:
            extracted = self._text_pages(path, detected)
            if isinstance(extracted, Failed):
                return extracted
            pages = extracted
            sources = [PageTextSource.text_layer] * len(pages)
            needs_ocr = [
                i
                for i, t in enumerate(pages)
                if len(t.strip()) < self.container.settings.min_text_layer_chars
            ]
            if needs_ocr:
                pages = self._ocr(
                    ctx,
                    gateway,
                    path.read_bytes(),
                    MEDIA_TYPES[detected],
                    pages,
                    needs_ocr,
                    all_pages=detected != DetectedFileType.pdf,
                )
                sources = [
                    PageTextSource.ocr if i in needs_ocr or i >= len(sources) else sources[i]
                    for i in range(len(pages))
                ]
            with self.container.session() as session:
                results.save_pages(session, ctx.document_id, list(zip(pages, sources, strict=True)))
                session.commit()

        doc_type, method = self._classify(ctx, gateway, pages)
        with self.container.session() as session:
            doc = session.get(Document, ctx.document_id)
            assert doc is not None  # noqa: S101
            doc.doc_type = DocumentType(doc_type.value)
            doc.classification_method = method
            doc.page_count = len(pages)
            audit.record(
                session,
                "document_classified",
                shipment_id=doc.shipment_id,
                document_id=doc.id,
                job_id=ctx.job_id,
                details={
                    "doc_type": doc_type.value,
                    "method": method.value,
                    "rules_version": CLS_RULES_VERSION,
                },
            )
            session.commit()

        if doc_type in PAGE_SCHEMAS:
            if gateway is None:
                raise _Pause(MODEL_UNCONFIGURED)
            for index, text in enumerate(pages):
                self._extract_page(ctx, gateway, doc_type, index + 1, len(pages), text)

        with self.container.session() as session:
            doc = session.get(Document, ctx.document_id)
            assert doc is not None  # noqa: S101
            summary = results.finalize_document(
                session, doc, PIPELINE_VERSION, self.vcfg, self.rcfg
            )
            audit.record(
                session,
                "document_finalized",
                shipment_id=doc.shipment_id,
                document_id=doc.id,
                job_id=ctx.job_id,
                details={**summary, "pipeline_version": PIPELINE_VERSION},
            )
            session.commit()
        log_event(logger, "document_finalized", document_id=ctx.document_id, **summary)
        return Succeeded()

    def _text_pages(self, path: Path, detected: DetectedFileType) -> list[str] | Failed:
        if detected != DetectedFileType.pdf:
            return [""]
        settings = self.container.settings
        outcome = run_sandboxed(
            "cargomind.adapters.text.pdf_text:extract_pages",
            {
                "path": str(path),
                "decompression_limit_bytes": settings.pdf_decompression_limit_bytes,
            },
            timeout_seconds=settings.pdf_parse_timeout_seconds,
            memory_mb=settings.pdf_parse_memory_mb,
        )
        if outcome.status != "ok" or outcome.result is None:
            return Failed(
                {"timeout": "parse_timeout", "memory_exceeded": "parse_memory_exceeded"}.get(
                    outcome.status, "parse_crashed"
                )
            )
        status = str(outcome.result.get("status"))
        if status != "ok":
            return Failed(_TEXT_FAILURES.get(status, "unreadable_pdf"))
        return [str(p) for p in outcome.result["pages"]]

    def _document_calls(self, ctx: JobContext) -> int:
        with self.container.session() as session:
            return int(
                session.scalar(
                    select(func.count())
                    .select_from(ModelCall)
                    .where(
                        ModelCall.job_id == ctx.job_id,
                        ModelCall.status != ModelCallStatus.rate_limited,
                    )
                )
                or 0
            )

    def _ocr(
        self,
        ctx: JobContext,
        gateway: ModelGateway | None,
        content: bytes,
        media_type: str,
        pages: list[str],
        indices: list[int],
        *,
        all_pages: bool,
    ) -> list[str]:
        if gateway is None or not (
            self.container.settings.ocr_configured or gateway.adapter.ocr_model_id
        ):
            raise _Pause(MODEL_UNCONFIGURED)
        try:
            result = gateway.ocr(
                content,
                media_type,
                None if all_pages else indices,
                CallContext(ctx.job_id, ctx.document_id, None, "ocr"),
            )
        except AttemptFailed as failed:
            # Not retried automatically; the user can reprocess (Phase 3b).
            raise _Fail(f"ocr_failed:{failed.error_code}"[:64]) from failed
        texts = list(pages)
        for page in result.pages:
            if all_pages and page.index >= len(texts):
                texts.extend([""] * (page.index + 1 - len(texts)))
            if 0 <= page.index < len(texts):
                texts[page.index] = page.text
        return texts

    def _classify(
        self, ctx: JobContext, gateway: ModelGateway | None, pages: list[str]
    ) -> tuple[DocType, ClassificationMethod]:
        decision = classify(pages)
        if decision.doc_type is not None:
            return decision.doc_type, ClassificationMethod.rule
        if gateway is None:
            raise _Pause(MODEL_UNCONFIGURED)
        allowed = budget_rules.may_classify(self.policy, 0, self._document_calls(ctx), len(pages))
        if not allowed.allowed:
            return DocType.other_unknown, ClassificationMethod.model
        settings = self.container.settings
        request = ChatRequest(
            messages=self._messages(
                lambda n: classification_v1.build_messages("\n".join(pages), n)
            ),
            schema_name="document_classification",
            json_schema=json_schema(ClassificationAnswer),
            temperature=settings.model_temperature,
            max_output_tokens=64,
        )
        try:
            result = gateway.chat(
                request,
                CallContext(ctx.job_id, ctx.document_id, None, classification_v1.PROMPT_VERSION),
            )
        except AttemptFailed:
            return DocType.other_unknown, ClassificationMethod.model
        parsed = parse_output(result.content, ClassificationAnswer)
        if not parsed.ok or not isinstance(parsed.value, ClassificationAnswer):
            return DocType.other_unknown, ClassificationMethod.model
        return DocType(parsed.value.doc_type.value), ClassificationMethod.model

    def _messages(self, build: Callable[[str], list[dict[str, str]]]) -> list[dict[str, str]]:
        for _ in range(3):
            try:
                return build(self.nonce())
            except DelimiterCollisionError:
                continue
        raise _Pause("delimiter_collision")

    def _extract_page(
        self,
        ctx: JobContext,
        gateway: ModelGateway,
        doc_type: DocType,
        page: int,
        page_count: int,
        text: str,
    ) -> None:
        with self.container.session() as session:
            if results.page_done(session, ctx.document_id, page, PIPELINE_VERSION, self._since):
                return
        settings = self.container.settings
        model_cls = PAGE_SCHEMAS[doc_type]
        schema = json_schema(model_cls)
        attempts = 0
        last_error = "no attempt made"
        while True:
            decision = budget_rules.may_extract(
                self.policy, attempts, self._document_calls(ctx), page_count
            )
            if not decision.allowed:
                self._page_failed(ctx, page, f"{decision.reason}; last error: {last_error}")
                return
            attempts += 1
            request = ChatRequest(
                messages=self._messages(
                    lambda n: extraction_v1.build_messages(doc_type, page, page_count, text, n)
                ),
                schema_name=schema_name(doc_type),
                json_schema=schema,
                temperature=settings.model_temperature,
                max_output_tokens=settings.model_max_output_tokens,
            )
            try:
                result = gateway.chat(
                    request,
                    CallContext(ctx.job_id, ctx.document_id, page, extraction_v1.PROMPT_VERSION),
                )
            except AttemptFailed as failed:
                last_error = failed.error_code
                continue
            parsed = parse_output(result.content, model_cls)
            if not parsed.ok or parsed.value is None:
                last_error = f"{parsed.error_kind}: {'; '.join(parsed.errors[:3])}"[:200]
                log_event(
                    logger,
                    "extraction_output_invalid",
                    logging.WARNING,
                    document_id=ctx.document_id,
                    page=page,
                    attempt=attempts,
                    error_kind=parsed.error_kind,
                )
                continue
            prov = results.Provenance(
                provider=gateway.adapter.provider,
                model=settings.model_name or gateway.adapter.model_id,
                model_version=gateway.adapter.model_id,
                prompt_version=extraction_v1.PROMPT_VERSION,
                pipeline_version=PIPELINE_VERSION,
                schema_attempt=attempts,
            )
            with self.container.session() as session:
                doc = session.get(Document, ctx.document_id)
                assert doc is not None  # noqa: S101
                results.save_page_fields(
                    session, doc, page, text, results.flatten(parsed.value), prov
                )
                if parsed.repairs:
                    audit.record(
                        session,
                        "extraction_repaired",
                        shipment_id=doc.shipment_id,
                        document_id=doc.id,
                        job_id=ctx.job_id,
                        details={"page": page, "repairs": parsed.repairs},
                    )
                session.commit()
            return

    def _page_failed(self, ctx: JobContext, page: int, reason: str) -> None:
        with self.container.session() as session:
            doc = session.get(Document, ctx.document_id)
            assert doc is not None  # noqa: S101
            spec = exc_rules.page_failure(doc.id, page, reason)
            results.create_exceptions(session, doc.shipment_id, [spec])
            audit.record(
                session,
                "page_extraction_failed",
                shipment_id=doc.shipment_id,
                document_id=doc.id,
                job_id=ctx.job_id,
                details={"page": page},
            )
            session.commit()
        log_event(
            logger,
            "page_extraction_failed",
            logging.WARNING,
            document_id=ctx.document_id,
            page=page,
        )
