"""Request and response schemas for /api/v1."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ShipmentCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    reference: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=5000)

    @field_validator("name")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class ShipmentUpdate(StrictModel):
    """Editable metadata only; `status` or unknown fields are rejected with 422 (AC-62)."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    reference: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=5000)

    @field_validator("name")
    @classmethod
    def _not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("must not be blank")
        return value


class DocumentOut(BaseModel):
    id: str
    shipment_id: str
    original_filename: str
    detected_type: str
    size_bytes: int
    sha256: str
    page_count: int | None
    status: str
    failure_reason: str | None
    doc_type: str | None
    classification_method: str | None
    created_at: datetime
    updated_at: datetime


class ShipmentOut(BaseModel):
    id: str
    name: str
    reference: str | None
    notes: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    documents: list[DocumentOut] | None = None


class ShipmentDeleted(BaseModel):
    id: str
    deleted: bool
    documents_deleted: int
    files_deleted: int


class JobOut(BaseModel):
    id: str
    document_id: str
    status: str
    attempts: int
    pause_reason: str | None
    resume_at: datetime | None
    claimed_at: datetime | None
    finished_at: datetime | None
    error_code: str | None
    pipeline_version: str
    created_at: datetime
    updated_at: datetime


class PausedJobOut(BaseModel):
    job_id: str
    document_id: str
    pause_reason: str | None
    resume_at: datetime | None


class WorkerOut(BaseModel):
    state: str


class QueueOut(BaseModel):
    worker: WorkerOut
    counts: dict[str, int]
    running_job_id: str | None
    paused: list[PausedJobOut]
    next_resume_at: datetime | None


class ShipmentSummaryOut(ShipmentOut):
    """A shipment with the counts the Shipments list shows (AC-89)."""

    documents_total: int
    documents_by_status: dict[str, int]
    exceptions_open: int
    last_activity_at: datetime | None
    #: True only for shipments created by the synthetic-example seed script.
    synthetic_example: bool
    #: A seed-script fixture: a page failed by a fake model (labelled in the UI).
    simulated_failure_fixture: bool = False
    approved_by: str | None
    approved_at: datetime | None


class ShipmentSummaryPage(BaseModel):
    items: list[ShipmentSummaryOut]
    total: int
    limit: int
    offset: int


class QueueDocumentOut(BaseModel):
    document_id: str
    document_status: str
    failure_reason: str | None
    page_count: int | None
    job_id: str | None
    job_status: str | None
    #: 1-based place in the worker's claim order (running jobs count as ahead).
    position: int | None
    pages_ahead: int | None
    pause_reason: str | None
    resume_at: datetime | None
    error_code: str | None
    #: Arithmetic on the configured limits (see `basis`); None when the queue cannot move.
    estimated_wait_seconds: int | None
    updated_at: datetime | None


class QueueModelOut(BaseModel):
    configured: bool
    requests_per_minute: int
    seconds_per_request: float


class ShipmentQueueOut(BaseModel):
    """A shipment's live queue (AC-90)."""

    worker: WorkerOut
    model: QueueModelOut
    blocked_reason: str | None
    held_until: datetime | None
    basis: str
    documents: list[QueueDocumentOut]


class ExceptionOut(BaseModel):
    id: str
    shipment_id: str
    document_id: str | None
    source_type: str
    source_id: str
    severity: str
    status: str
    title: str
    explanation: str
    reviewer: str | None
    status_changed_at: datetime | None
    resolution_note: str | None = None
    dismiss_reason: str | None = None
    source_changed: bool = False
    source_changed_at: datetime | None = None
    created_at: datetime


class ModelUsageOut(BaseModel):
    model: str
    role: str
    requests_today: int
    requests_per_day_limit: int
    requests_last_minute: int
    requests_per_minute_limit: int
    input_tokens_last_minute: int
    input_tokens_per_minute_limit: int
    input_tokens_today: int
    output_tokens_today: int
    thought_tokens_today: int
    cache_hits_today: int
    #: Requests today per source kind (`app`, `evaluation`), from the shared ledger.
    requests_today_by_source: dict[str, int] = {}
    #: Extraction output validity, first attempts only (ADR 0029).
    first_attempt_valid_today: int = 0
    first_attempt_valid_after_repair_today: int = 0
    first_attempt_invalid_today: int = 0
    retry_calls_today: int = 0
    resets_at: datetime


class SourceUsageOut(BaseModel):
    requests: int
    input_tokens: int
    output_tokens: int
    total_tokens: int


class EvaluationRunUsageOut(BaseModel):
    run_id: str
    requests: int
    input_tokens: int


class UsageOut(BaseModel):
    models_today: list[ModelUsageOut] = []
    #: App vs evaluation (ADR 0041: one ledger, written by both).
    by_source: dict[str, SourceUsageOut] = {}
    evaluation_runs: list[EvaluationRunUsageOut] = []
    period_start: datetime
    period_end: datetime
    requests: int
    requests_with_unknown_usage: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    monthly_token_budget: int
    budget_remaining: int
    source: str


class HealthDatabase(BaseModel):
    reachable: bool


class HealthWorker(BaseModel):
    state: str
    paused_jobs: int
    pause_reasons: dict[str, int]


class HealthModel(BaseModel):
    role: str
    model: str
    status: Literal["verified", "changed", "unverified", "disabled"]


class HealthModels(BaseModel):
    #: False when the startup models.list check did not run (no Gemini adapter).
    checked: bool
    items: list[HealthModel]


class HealthOut(BaseModel):
    status: str
    version: str
    database: HealthDatabase
    worker: HealthWorker
    models: HealthModels


# --- Phase 3b: review, reprocess, delete, audit ---

Reviewer = Field(min_length=1, max_length=100, description="Reviewer name (not authenticated)")


class _ReviewerModel(StrictModel):
    reviewer: str = Reviewer

    @field_validator("reviewer")
    @classmethod
    def _reviewer_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()


class FieldReview(_ReviewerModel):
    action: Literal["confirm", "correct"]
    value: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=5000)


class ExceptionReview(_ReviewerModel):
    status: Literal["open", "in_review", "resolved", "dismissed"]
    note: str | None = Field(default=None, max_length=5000)
    reason: str | None = Field(default=None, max_length=5000)


class ShipmentApprove(_ReviewerModel):
    note: str | None = Field(default=None, max_length=5000)


class ReprocessRequest(_ReviewerModel):
    force_ocr: bool = False


class DocumentDelete(_ReviewerModel):
    reason: str = Field(min_length=1, max_length=5000)

    @field_validator("reason")
    @classmethod
    def _reason_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()


class FieldRecOut(BaseModel):
    result_id: str
    canonical_field: str
    status: str


class FieldOut(BaseModel):
    id: str
    document_id: str
    page_number: int
    field_path: str
    value: str | None
    value_kind: Literal["human_confirmed", "uncertain", "validated", "ai_extracted"]
    raw_value: str | None
    normalized_value: str | None
    human_value: str | None
    uncertain: bool
    uncertain_reason: str | None
    null_reason: str | None
    source_excerpt: str | None
    excerpt_verified: bool | None
    excerpt_match_type: str | None
    value_in_excerpt: bool | None
    schema_attempt: int | None
    validation_status: str
    review_status: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    provider: str
    model: str
    model_version: str
    prompt_version: str
    pipeline_version: str
    reconciliation: list[FieldRecOut]
    proposal_value: str | None


class ValidationOut(BaseModel):
    id: str
    document_id: str
    rule_id: str
    rule_name: str
    subject_key: str
    result: str
    severity: str
    field_ids: list[str]
    explanation: str
    expected: str | None
    actual: str | None


class ReconciliationOut(BaseModel):
    id: str
    canonical_field: str
    document_a_id: str
    document_b_id: str
    value_a: str | None
    value_b: str | None
    status: str
    explanation: str


class PageFailureOut(BaseModel):
    exception_id: str
    status: str
    explanation: str


class PageOut(BaseModel):
    page: int
    #: text_layer | ocr | unavailable; None if the page was never read.
    source: str | None
    has_text: bool
    #: Size at 100% zoom in CSS pixels (PDF points x 96/72; image pixels).
    width: float | None
    height: float | None
    fields: int
    #: Set when the page's extraction failed; that exception owns its fields (AC-69).
    failure: PageFailureOut | None


class DocumentPagesOut(BaseModel):
    """Per-page status for Document Inspection (AC-91)."""

    document_id: str
    page_count: int
    pages: list[PageOut]


class PageTextOut(BaseModel):
    document_id: str
    page: int
    source: str | None
    text: str | None


class EvidenceBoxOut(BaseModel):
    """A box as fractions of the page, top-left origin."""

    x: float
    y: float
    w: float
    h: float


class FieldEvidenceOut(BaseModel):
    """Where the field's verified excerpt is on its cited page (AC-92). `occurrences` is
    empty when it cannot be located; `reason` says why. Boxes are never invented."""

    field_id: str
    document_id: str
    page: int
    page_source: str | None
    excerpt: str | None
    excerpt_verified: bool | None
    match_type: str | None
    #: text_layer (PDF character boxes) | ocr_words (Tesseract word boxes) | None
    method: str | None
    occurrences: list[list[EvidenceBoxOut]]
    reason: str | None


class FieldHistoryOut(BaseModel):
    id: str
    action: str
    reviewer: str
    note: str | None
    before_value: str | None
    after_value: str | None
    created_at: datetime


class DocumentDeleted(BaseModel):
    id: str
    deleted: bool


class AuditEventOut(BaseModel):
    id: str
    event_type: str
    actor: str
    shipment_id: str | None
    document_id: str | None
    job_id: str | None
    entity_type: str | None
    entity_id: str | None
    details: dict[str, Any]
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    total: int
    limit: int
    offset: int


class CountsByStatus(BaseModel):
    total: int
    by_status: dict[str, int]


class OpenExceptionCounts(BaseModel):
    total: int
    by_severity: dict[str, int]


class OverviewOut(BaseModel):
    shipments: CountsByStatus
    documents: CountsByStatus
    fields_needing_review: int
    exceptions_open: OpenExceptionCounts
    reconciliation: CountsByStatus


# --- Review triage (AC-94 to AC-96; read-only) ---


class EvidenceOut(BaseModel):
    """One stored field's value and evidence."""

    field_id: str
    document_id: str
    document_name: str
    page: int
    field_path: str
    value: str | None
    normalized_value: str | None
    raw_value: str | None
    human_value: str | None
    value_kind: str
    review_status: str
    source_excerpt: str | None
    excerpt_verified: bool | None
    excerpt_match_type: str | None
    uncertain_reason: str | None


class MatrixDocumentOut(BaseModel):
    id: str
    filename: str
    doc_type: str | None
    status: str


class MatrixCellOut(BaseModel):
    #: value | missing | not_comparable. Documents absent from a row were not compared on it.
    state: str
    evidence: EvidenceOut | None = None
    reason: str | None = None


class MatrixPairOut(BaseModel):
    result_id: str
    status: str
    explanation: str
    document_a_id: str
    document_b_id: str
    value_a: str | None
    value_b: str | None
    a: EvidenceOut | None
    b: EvidenceOut | None


class MatrixRowOut(BaseModel):
    canonical_field: str
    #: The worst status among the row's pairs.
    status: str
    counts: dict[str, int]
    cells: dict[str, MatrixCellOut]
    pairs: list[MatrixPairOut]


class ReconciliationMatrixOut(BaseModel):
    shipment_id: str
    documents: list[MatrixDocumentOut]
    rows: list[MatrixRowOut]


class ExceptionDocumentOut(BaseModel):
    id: str
    filename: str


class ExceptionRowOut(ExceptionOut):
    #: validation | reconciliation | page_failure | proposal
    kind: str
    fields: list[str]
    page: int | None
    rule_id: str | None
    documents: list[ExceptionDocumentOut]
    shipment_name: str


class ExceptionCountsOut(BaseModel):
    status: dict[str, int]
    severity: dict[str, int]
    source_changed: int


class ExceptionRowsOut(BaseModel):
    items: list[ExceptionRowOut]
    total: int
    counts: ExceptionCountsOut


class ExceptionHistoryOut(BaseModel):
    at: datetime
    #: created | status_changed | source_changed | source_restored
    event: str
    actor: str
    note: str | None
    from_status: str | None
    to_status: str | None


class ExceptionSourceOut(BaseModel):
    #: validation | reconciliation | proposal | page_failure
    kind: str
    rule_id: str | None = None
    rule_name: str | None = None
    result: str | None = None
    severity: str | None = None
    explanation: str | None = None
    expected: str | None = None
    actual: str | None = None
    fields: list[EvidenceOut] = []
    canonical_field: str | None = None
    status: str | None = None
    value_a: str | None = None
    value_b: str | None = None
    document_a_id: str | None = None
    document_b_id: str | None = None
    a: EvidenceOut | None = None
    b: EvidenceOut | None = None
    field: EvidenceOut | None = None
    proposal_value: str | None = None
    document_id: str | None = None
    document_name: str | None = None
    page: int | None = None


class ExceptionDetailOut(ExceptionRowOut):
    #: None when the stored result behind it no longer exists.
    source: ExceptionSourceOut | None
    history: list[ExceptionHistoryOut]


class ApprovalItemOut(BaseModel):
    kind: str  # exception | document
    id: str
    label: str
    status: str
    severity: str | None
    reason: str | None = None
    #: Documents only: why the newest job waits (as in the queue view).
    pause_reason: str | None = None
    #: Exceptions only: what it is about (as in the exception rows).
    exception_kind: str | None = None
    fields: list[str] = []
    page: int | None = None
    rule_id: str | None = None
    documents: list[str] = []


class ApprovalBlockerOut(BaseModel):
    #: no_documents | open_exceptions | source_changed | documents_not_ready
    code: str
    items: list[ApprovalItemOut]


class LastApprovalOut(BaseModel):
    reviewer: str
    at: datetime
    note: str | None


class ApprovalRemovedOut(BaseModel):
    at: datetime
    document_id: str | None
    document_name: str | None
    reason: str


class ApprovalStateOut(BaseModel):
    shipment_id: str
    status: str
    approved: bool
    ready: bool
    #: The 409 code an approve request would receive now; None if it would succeed.
    api_code: str | None
    blockers: list[ApprovalBlockerOut]
    last_approval: LastApprovalOut | None
    approval_removed: ApprovalRemovedOut | None


# --- Work lists across shipments (AC-97 to AC-99; read-only) ---


class ActivityEventOut(AuditEventOut):
    shipment_name: str | None
    document_name: str | None


class ActivityOut(BaseModel):
    items: list[ActivityEventOut]
    total: int
    limit: int
    offset: int
    #: Counts in scope before the type and actor filters.
    event_types: dict[str, int]
    actors: dict[str, int]


class DocumentRowOut(BaseModel):
    id: str
    shipment_id: str
    shipment_name: str
    original_filename: str
    detected_type: str
    doc_type: str | None
    status: str
    failure_reason: str | None
    pause_reason: str | None
    page_count: int | None
    fields_uncertain: int
    pages_failed: int
    created_at: datetime


class DocumentRowsOut(BaseModel):
    items: list[DocumentRowOut]
    total: int
    limit: int
    offset: int
    by_status: dict[str, int]
    by_type: dict[str, int]


class QueueItemOut(BaseModel):
    id: str
    kind: Literal["failed_page", "proposal", "needs_review", "uncertain_field"]
    shipment_id: str
    shipment_name: str | None
    document_id: str | None
    document_name: str | None
    page: int | None
    field_id: str | None
    field_path: str | None
    exception_id: str | None
    exception_status: str | None
    severity: str | None
    reason: str | None
    created_at: datetime


class ReviewQueueOut(BaseModel):
    items: list[QueueItemOut]
    total: int
    limit: int
    offset: int
    counts: dict[str, int]
    counts_total: int
