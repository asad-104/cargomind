"""Pipeline job handler.

Flow per document:
1. Page text: the PDF text layer (pypdf, sandboxed). Pages without one are rendered
   one at a time (pypdfium2, sandboxed; image uploads are used as-is) and read with
   Tesseract when it is available. Stored in `document_pages` (text_layer | ocr |
   unavailable) and reused on later runs unless `force_ocr` (AC-72, AC-80).
2. Rule classification; the model only when inconclusive.
3. Page-scoped extraction with bounded retries (ADR 0008, 0014):
   - route (a) "tesseract": OCR text through the text prompt
   - route (b) "image": the page image is sent; excerpts are verified against OCR
     text when available, otherwise values are uncertain ("not independently
     verifiable"), never verified against the model's own output
4. Finalize: normalize, validate, reconcile, exceptions.

- No model configured and the document needs one → pause `model_unconfigured`.
- Tesseract needed but missing → pause `ocr_unavailable`.
- Gateway pauses (rate limit, daily quota, budget, auth, verification, billing,
  model version change) → the job pauses; completed pages are kept and skipped.
- Safety block or invalid request → that page fails with the reason, no retry.
- A page whose budget runs out → `extraction_failed` exception (Medium, AC-69).
Nothing is ever guessed or filled in (AC-18).
"""

from __future__ import annotations

import base64
import io
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from PIL import Image
from sqlalchemy import func, or_, select

from cargomind.adapters.model.base import OUTPUT_TRUNCATED, ChatRequest, ImagePart, is_truncated
from cargomind.adapters.text.tesseract import (
    OcrEngine,
    OcrFailedError,
    OcrUnavailableError,
    TesseractOcr,
)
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
from cargomind.pipeline.prompts import (
    classification_image_v1,
    classification_v1,
    extraction_image_v2,
    extraction_v2,
)
from cargomind.pipeline.prompts.data_block import DelimiterCollisionError
from cargomind.pipeline.reconciliation import ReconciliationConfig
from cargomind.pipeline.schemas import (
    PAGE_SCHEMAS,
    SCHEMA_VERSION,
    ClassificationAnswer,
    json_schema,
    schema_name,
)
from cargomind.pipeline.types import DocType
from cargomind.pipeline.validation import ValidationConfig
from cargomind.services import audit, results
from cargomind.services.container import Container
from cargomind.services.job_outcomes import Failed, JobContext, Outcome, Paused, Succeeded
from cargomind.services.model_gateway import (
    AttemptFailed,
    CallContext,
    Mode,
    ModelGateway,
    NonRetryable,
    PauseJob,
)
from cargomind.services.versions import PIPELINE_VERSION

logger = logging.getLogger(__name__)

MODEL_UNCONFIGURED = "model_unconfigured"
OCR_UNAVAILABLE = "ocr_unavailable"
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


@dataclass
class _Doc:
    id: str
    sha256: str
    path: Path
    detected: DetectedFileType


class PipelineHandler:
    def __init__(
        self,
        container: Container,
        gateway_factory: GatewayFactory,
        nonce: Callable[[], str] = lambda: secrets.token_hex(16),
        ocr_engine: OcrEngine | None = None,
        *,
        call_mode: Mode = "app",
        model_id: str | None = None,
    ) -> None:
        self.container = container
        self.gateway_factory = gateway_factory
        #: "evaluation" with a fixed model for an evaluation arm: no fallback (ADR 0026 §6).
        self.call_mode: Mode = call_mode
        self.model_id = model_id
        self.nonce = nonce
        s = container.settings
        self.ocr: OcrEngine = ocr_engine or TesseractOcr(
            s.tesseract_command,
            s.tesseract_language,
            s.tesseract_timeout_seconds,
            s.tesseract_memory_mb,
        )
        self._since: datetime | None = None
        self._images: dict[int, ImagePart] = {}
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
        finally:
            self._images = {}

    # --- steps ---

    def _run(self, ctx: JobContext) -> Outcome:
        with self.container.session() as session:
            row = session.get(Document, ctx.document_id)
            job = session.get(ProcessingJob, ctx.job_id)
            if row is None or job is None:
                return Failed("document_missing")
            doc = _Doc(
                row.id,
                row.sha256,
                self.container.storage.path_for(row.stored_name),
                row.detected_type,
            )
            force_ocr = job.force_ocr
            # A reprocess extracts every page again; only work from this run counts as done.
            self._since = job.created_at if job.reprocess else None
            stored = results.load_pages(session, ctx.document_id)
        gateway = self.gateway_factory()

        if stored is not None and not force_ocr:
            pages = stored  # reuse: no repeated OCR (AC-72)
        else:
            extracted = self._read_pages(doc)
            if isinstance(extracted, Failed):
                return extracted
            pages = extracted
            with self.container.session() as session:
                results.save_pages(session, ctx.document_id, pages)
                session.commit()
        texts = [text for text, _ in pages]

        doc_type, method = self._classify(ctx, gateway, doc, pages)
        with self.container.session() as session:
            row = session.get(Document, ctx.document_id)
            assert row is not None  # noqa: S101
            row.doc_type = DocumentType(doc_type.value)
            row.classification_method = method
            row.page_count = len(pages)
            audit.record(
                session,
                "document_classified",
                shipment_id=row.shipment_id,
                document_id=row.id,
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
            for index, (text, source) in enumerate(pages):
                self._extract_page(ctx, gateway, doc, doc_type, index + 1, len(texts), text, source)

        with self.container.session() as session:
            row = session.get(Document, ctx.document_id)
            assert row is not None  # noqa: S101
            summary = results.finalize_document(
                session, row, PIPELINE_VERSION, self.vcfg, self.rcfg
            )
            audit.record(
                session,
                "document_finalized",
                shipment_id=row.shipment_id,
                document_id=row.id,
                job_id=ctx.job_id,
                details={**summary, "pipeline_version": PIPELINE_VERSION},
            )
            session.commit()
        log_event(logger, "document_finalized", document_id=ctx.document_id, **summary)
        return Succeeded()

    # --- page text and images ---

    def _text_layer(self, doc: _Doc) -> list[str] | Failed:
        if doc.detected != DetectedFileType.pdf:
            return [""]
        settings = self.container.settings
        outcome = run_sandboxed(
            "cargomind.adapters.text.pdf_text:extract_pages",
            {
                "path": str(doc.path),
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

    def _page_image(self, doc: _Doc, index: int) -> ImagePart:
        """One page as an image: image uploads as-is; PDF pages rendered in the sandbox."""
        if index in self._images:
            return self._images[index]
        if doc.detected != DetectedFileType.pdf:
            data = doc.path.read_bytes()
            with Image.open(io.BytesIO(data)) as probe:  # header only; size was checked at upload
                width, height = probe.size
            image = ImagePart(MEDIA_TYPES[doc.detected], data, width, height)
        else:
            settings = self.container.settings
            outcome = run_sandboxed(
                "cargomind.adapters.text.render:render_page",
                {
                    "path": str(doc.path),
                    "page_index": index,
                    "dpi": settings.render_dpi,
                    "max_pixels": settings.render_max_pixels,
                },
                timeout_seconds=settings.pdf_parse_timeout_seconds,
                memory_mb=settings.pdf_parse_memory_mb,
            )
            result = outcome.result or {}
            if outcome.status != "ok" or result.get("status") != "ok":
                raise _Fail(f"render_failed:{outcome.status}:{result.get('status')}"[:64])
            image = ImagePart(
                "image/png",
                base64.b64decode(str(result["png_b64"])),
                int(result["width"]),
                int(result["height"]),
            )
        self._images[index] = image
        return image

    def _read_pages(self, doc: _Doc) -> list[tuple[str, PageTextSource]] | Failed:
        layer = self._text_layer(doc)
        if isinstance(layer, Failed):
            return layer
        settings = self.container.settings
        pages: list[tuple[str, PageTextSource]] = []
        for index, text in enumerate(layer):
            if len(text.strip()) >= settings.min_text_layer_chars:
                pages.append((text, PageTextSource.text_layer))
                continue
            if not self.ocr.available():
                if settings.page_image_route == "tesseract":
                    raise _Pause(OCR_UNAVAILABLE)
                pages.append(("", PageTextSource.unavailable))
                continue
            try:
                pages.append(
                    (self.ocr.image_to_text(self._page_image(doc, index).data), PageTextSource.ocr)
                )
            except (OcrFailedError, OcrUnavailableError) as exc:
                log_event(
                    logger,
                    "ocr_failed",
                    logging.WARNING,
                    document_id=doc.id,
                    page=index + 1,
                    error_type=type(exc).__name__,
                )
                pages.append(("", PageTextSource.unavailable))
        return pages

    # --- model calls ---

    def _document_calls(self, ctx: JobContext) -> int:
        """Calls that count against the per-document budget (ADR 0014). Requests that
        returned no output because of a provider 5xx or a timeout do not count (B2, dev
        pass 1); the gateway pauses the job on those instead."""
        with self.container.session() as session:
            return int(
                session.scalar(
                    select(func.count())
                    .select_from(ModelCall)
                    .where(
                        ModelCall.job_id == ctx.job_id,
                        ModelCall.status.not_in(
                            [
                                ModelCallStatus.rate_limited,
                                ModelCallStatus.cache_hit,
                                ModelCallStatus.timeout,
                            ]
                        ),
                        or_(ModelCall.error_code.is_(None), ModelCall.error_code != "server_error"),
                    )
                )
                or 0
            )

    def _page_attempts(self, ctx: JobContext, page: int) -> int:
        """Earlier attempts on this page in this job that returned output (an invalid
        answer). Counted from stored calls, so a pause and resume never reset the budget."""
        with self.container.session() as session:
            return int(
                session.scalar(
                    select(func.count())
                    .select_from(ModelCall)
                    .where(
                        ModelCall.job_id == ctx.job_id,
                        ModelCall.page == page,
                        ModelCall.status == ModelCallStatus.succeeded,
                    )
                )
                or 0
            )

    def _classify(
        self,
        ctx: JobContext,
        gateway: ModelGateway | None,
        doc: _Doc,
        pages: list[tuple[str, PageTextSource]],
    ) -> tuple[DocType, ClassificationMethod]:
        texts = [text for text, _ in pages]
        decision = classify(texts)
        if decision.doc_type is not None:
            return decision.doc_type, ClassificationMethod.rule
        if gateway is None:
            raise _Pause(MODEL_UNCONFIGURED)
        allowed = budget_rules.may_classify(self.policy, 0, self._document_calls(ctx), len(pages))
        if not allowed.allowed:
            return DocType.other_unknown, ClassificationMethod.model
        settings = self.container.settings
        has_text = any(t.strip() for t in texts)
        if has_text:
            messages = self._messages(
                lambda n: classification_v1.build_messages("\n".join(texts), n)
            )
            images: tuple[ImagePart, ...] = ()
            prompt_version = classification_v1.PROMPT_VERSION
        else:
            messages = classification_image_v1.build_messages()
            images = (self._page_image(doc, 0),)
            prompt_version = classification_image_v1.PROMPT_VERSION
        request = ChatRequest(
            messages=messages,
            schema_name="document_classification",
            json_schema=json_schema(ClassificationAnswer),
            temperature=settings.model_temperature,
            max_output_tokens=256,
            images=images,
        )
        try:
            result = gateway.chat(
                request,
                CallContext(
                    ctx.job_id,
                    ctx.document_id,
                    None,
                    prompt_version,
                    SCHEMA_VERSION,
                    doc.sha256,
                    mode=self.call_mode,
                    model_id=self.model_id,
                ),
            )
        except (AttemptFailed, NonRetryable):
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
        doc: _Doc,
        doc_type: DocType,
        page: int,
        page_count: int,
        text: str,
        source: PageTextSource,
    ) -> None:
        with self.container.session() as session:
            if results.page_done(session, ctx.document_id, page, PIPELINE_VERSION, self._since):
                return
        settings = self.container.settings
        use_image = settings.page_image_route == "image" and source != PageTextSource.text_layer
        if not use_image and source == PageTextSource.unavailable:
            self._page_failed(ctx, page, "no page text: OCR failed or unavailable")
            return
        # Excerpts are verified only against independent text (text layer or Tesseract).
        verify_text: str | None = text if source != PageTextSource.unavailable else None
        model_cls = PAGE_SCHEMAS[doc_type]
        schema = json_schema(model_cls)
        prompt_version = (
            extraction_image_v2.PROMPT_VERSION if use_image else extraction_v2.PROMPT_VERSION
        )
        attempts = self._page_attempts(ctx, page)
        last_error = "no attempt made"
        while True:
            decision = budget_rules.may_extract(
                self.policy, attempts, self._document_calls(ctx), page_count
            )
            if not decision.allowed:
                self._page_failed(ctx, page, f"{decision.reason}; last error: {last_error}")
                return
            attempts += 1
            if use_image:
                messages = extraction_image_v2.build_messages(doc_type, page, page_count)
                images: tuple[ImagePart, ...] = (self._page_image(doc, page - 1),)
            else:
                messages = self._messages(
                    lambda n: extraction_v2.build_messages(doc_type, page, page_count, text, n)
                )
                images = ()
            request = ChatRequest(
                messages=messages,
                schema_name=schema_name(doc_type),
                json_schema=schema,
                temperature=settings.model_temperature,
                max_output_tokens=settings.model_max_output_tokens,
                images=images,
            )
            call = CallContext(
                ctx.job_id,
                ctx.document_id,
                page,
                prompt_version,
                SCHEMA_VERSION,
                doc.sha256,
                attempts,
                mode=self.call_mode,
                model_id=self.model_id,
            )
            try:
                result = gateway.chat(request, call)
                if is_truncated(result):
                    # a1 (dev pass 2): never accepted, never retried with the same settings.
                    self._mark_output(result.model_call_id, False, [], OUTPUT_TRUNCATED)
                    self._page_failed(
                        ctx,
                        page,
                        f"{OUTPUT_TRUNCATED}: the answer reached the output-token limit "
                        f"({request.max_output_tokens}); not retried, a retry with the same "
                        "settings repeats it",
                    )
                    return
                parsed = parse_output(result.content, model_cls)
                self._mark_output(result.model_call_id, parsed.ok, parsed.repairs)
                if result.cache_hit and (not parsed.ok or parsed.value is None):
                    # A cached invalid answer is not replayed: ask again (entry replaced).
                    result = gateway.chat(request, replace(call, use_cache=False))
                    parsed = parse_output(result.content, model_cls)
                    self._mark_output(result.model_call_id, parsed.ok, parsed.repairs)
            except AttemptFailed as failed:
                last_error = failed.error_code
                continue
            except NonRetryable as blocked:
                self._page_failed(ctx, page, f"{blocked.error_code}: {blocked.detail}")
                return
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
                    finish_reason=result.finish_reason,
                )
                continue
            prov = results.Provenance(
                provider=gateway.adapter.provider,
                model=result.model_id or gateway.adapter.model_id,
                model_version=result.provider_model or "unknown",
                prompt_version=prompt_version,
                pipeline_version=PIPELINE_VERSION,
                schema_attempt=attempts,
                output_repairs=tuple(parsed.repairs),
            )
            with self.container.session() as session:
                row = session.get(Document, ctx.document_id)
                assert row is not None  # noqa: S101
                results.save_page_fields(
                    session, row, page, verify_text, results.flatten(parsed.value), prov
                )
                if parsed.repairs:
                    audit.record(
                        session,
                        "extraction_repaired",
                        shipment_id=row.shipment_id,
                        document_id=row.id,
                        job_id=ctx.job_id,
                        details={"page": page, "repairs": parsed.repairs},
                    )
                session.commit()
            return

    def _mark_output(
        self, model_call_id: str | None, ok: bool, repairs: list[str], error: str | None = None
    ) -> None:
        with self.container.session() as session:
            results.mark_output(session, model_call_id, results.output_status(ok, repairs), error)
            session.commit()

    def _page_failed(self, ctx: JobContext, page: int, reason: str) -> None:
        with self.container.session() as session:
            row = session.get(Document, ctx.document_id)
            assert row is not None  # noqa: S101
            spec = exc_rules.page_failure(row.id, page, reason)
            results.create_exceptions(session, row.shipment_id, [spec])
            audit.record(
                session,
                "page_extraction_failed",
                shipment_id=row.shipment_id,
                document_id=row.id,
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
