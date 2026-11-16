"""Status and type enumerations stored as CHECK-constrained strings."""

from __future__ import annotations

from enum import StrEnum


class ShipmentStatus(StrEnum):
    open = "open"
    processing = "processing"
    needs_review = "needs_review"
    approved = "approved"


class DocumentStatus(StrEnum):
    uploaded = "uploaded"
    rejected = "rejected"
    queued = "queued"
    processing = "processing"
    paused = "paused"
    processed = "processed"
    failed = "failed"


class DetectedFileType(StrEnum):
    pdf = "pdf"
    png = "png"
    jpeg = "jpeg"


class DocumentType(StrEnum):
    commercial_invoice = "commercial_invoice"
    packing_list = "packing_list"
    bill_of_lading = "bill_of_lading"
    purchase_order = "purchase_order"
    delivery_instruction = "delivery_instruction"
    supporting_certificate = "supporting_certificate"
    other_unknown = "other_unknown"


class ClassificationMethod(StrEnum):
    rule = "rule"
    model = "model"


class JobStatus(StrEnum):
    queued = "queued"
    running = "running"
    paused = "paused"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


ACTIVE_JOB_STATUSES = (JobStatus.queued, JobStatus.running, JobStatus.paused)


class FieldKind(StrEnum):
    extracted = "extracted"
    proposal = "proposal"


class ReviewStatus(StrEnum):
    unreviewed = "unreviewed"
    confirmed = "confirmed"
    corrected = "corrected"


class FieldValidationStatus(StrEnum):
    not_validated = "not_validated"
    passed = "passed"
    failed = "failed"
    not_applicable = "not_applicable"


class ValidationOutcome(StrEnum):
    passed = "pass"
    failed = "fail"
    not_applicable = "not_applicable"


class ReconciliationStatus(StrEnum):
    match = "match"
    mismatch = "mismatch"
    missing_value = "missing_value"
    not_comparable = "not_comparable"
    needs_review = "needs_review"


class Severity(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class ExceptionStatus(StrEnum):
    open = "open"
    in_review = "in_review"
    resolved = "resolved"
    dismissed = "dismissed"


class ExceptionSourceType(StrEnum):
    validation_result = "validation_result"
    reconciliation_result = "reconciliation_result"
    field_proposal = "field_proposal"
    page_extraction_failure = "page_extraction_failure"


class ReviewActionType(StrEnum):
    confirm_field = "confirm_field"
    correct_field = "correct_field"
    add_note = "add_note"
    change_exception_status = "change_exception_status"
    approve_shipment = "approve_shipment"


class ModelCallStatus(StrEnum):
    succeeded = "succeeded"
    failed = "failed"
    rate_limited = "rate_limited"
    timeout = "timeout"
    #: Served from the local response cache: no request sent, no quota used (AC-79).
    cache_hit = "cache_hit"


class PageTextSource(StrEnum):
    text_layer = "text_layer"
    ocr = "ocr"
    #: No independent page text (route b without OCR, or OCR failed); stored text is "".
    unavailable = "unavailable"
