"""Request and response schemas for /api/v1."""

from __future__ import annotations

from datetime import datetime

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
    created_at: datetime


class UsageOut(BaseModel):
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


class HealthOut(BaseModel):
    status: str
    version: str
    database: HealthDatabase
    worker: HealthWorker
