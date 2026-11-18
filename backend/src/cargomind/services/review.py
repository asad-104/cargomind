"""Human review actions, reprocess, document delete and audit listing (Phase 3b).

Every write records a ReviewAction (reviewer, before/after) where it is a review
decision, and an AuditEvent (AC-42). Audit details hold identifiers and
statuses only, never field values or excerpts (AC-44); the values live in
ReviewAction rows.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from cargomind.adapters.storage.local import LocalStorage
from cargomind.db.enums import (
    ACTIVE_JOB_STATUSES,
    DocumentStatus,
    ExceptionStatus,
    FieldKind,
    JobStatus,
    ReviewActionType,
    ReviewStatus,
    ShipmentStatus,
)
from cargomind.db.models import (
    AuditEvent,
    Document,
    ExtractedField,
    ProcessingJob,
    ReviewAction,
    ShipmentException,
)
from cargomind.db.types import utcnow
from cargomind.logging_config import log_event
from cargomind.pipeline import normalization as nz
from cargomind.pipeline.schemas import field_kind
from cargomind.services import audit
from cargomind.services.errors import ConflictError, NotFoundError, UnprocessableError
from cargomind.services.fields import exception_dict, get_field
from cargomind.services.jobs import get_job
from cargomind.services.shipments import get_shipment_model, shipment_dict
from cargomind.services.versions import PIPELINE_VERSION

logger = logging.getLogger(__name__)

#: AC-37: Open → In review → Resolved | Dismissed; In review → Open; closed → Open with a note.
TRANSITIONS: dict[ExceptionStatus, set[ExceptionStatus]] = {
    ExceptionStatus.open: {ExceptionStatus.in_review},
    ExceptionStatus.in_review: {
        ExceptionStatus.resolved,
        ExceptionStatus.dismissed,
        ExceptionStatus.open,
    },
    ExceptionStatus.resolved: {ExceptionStatus.open},
    ExceptionStatus.dismissed: {ExceptionStatus.open},
}
CLOSED = (ExceptionStatus.resolved, ExceptionStatus.dismissed)
BLOCKING_DOCUMENT_STATUSES = (
    DocumentStatus.queued,
    DocumentStatus.processing,
    DocumentStatus.paused,
    DocumentStatus.failed,
)
DELETABLE_DOCUMENT_STATUSES = (DocumentStatus.failed, DocumentStatus.rejected)


def _blank(value: str | None) -> bool:
    return value is None or not value.strip()


# --- Fields (AC-39, AC-40, AC-75) ---

ACCEPTED_FORMATS = {
    "money": "a number with unambiguous separators, e.g. 1234.56 or 1,234.56",
    "quantity": "a number with unambiguous separators, optionally a unit, e.g. 1200 PCS",
    "count": "a whole number, e.g. 12",
    "weight": "a number with a unit kg, lb or t, e.g. 1250.5 kg",
    "date": "an ISO date YYYY-MM-DD, e.g. 2026-04-03",
    "currency": "an ISO 4217 code, e.g. EUR",
    "container": "4 letters ending in U, J or Z and 7 digits, e.g. CSQU3054383",
}


def check_correction(field_path: str, value: str) -> None:
    """Reject corrections that are ambiguous or unparseable without document conventions."""
    kind = field_kind(field_path)
    result = nz.normalize(kind, value, nz.DocContext())
    if result.uncertain or result.canonical is None:
        accepted = ACCEPTED_FORMATS.get(kind, "a non-empty value")
        raise UnprocessableError(
            f"Corrected value is ambiguous or not readable ({result.reason or 'unreadable'}). "
            f"Use {accepted}.",
            code="ambiguous_value",
        )


def review_field(
    session: Session,
    field_id: str,
    reviewer: str,
    action: str,
    value: str | None,
    note: str | None,
) -> dict[str, Any]:
    field = session.get(ExtractedField, field_id)
    if field is None:
        raise NotFoundError("Field not found")
    if field.kind != FieldKind.extracted:
        raise ConflictError(
            "Proposals cannot be reviewed directly; review the field",
            code="proposal_not_reviewable",
        )
    if action == "correct" and _blank(value):
        raise UnprocessableError("A correction needs a non-empty value", code="value_required")
    if action == "correct":
        check_correction(field.field_path, (value or "").strip())
    doc = session.get(Document, field.document_id)
    assert doc is not None  # noqa: S101
    before = field.human_value if field.human_value is not None else field.raw_value
    if action == "correct":
        field.review_status = ReviewStatus.corrected
        field.human_value = (value or "").strip()
    else:
        field.review_status = ReviewStatus.confirmed
        field.human_value = None  # confirms the AI value as extracted
    field.reviewed_by, field.reviewed_at = reviewer, utcnow()
    after = field.human_value if field.human_value is not None else field.raw_value
    session.add(
        ReviewAction(
            shipment_id=doc.shipment_id,
            target_type="field",
            target_id=field.id,
            action_type=ReviewActionType.correct_field
            if action == "correct"
            else ReviewActionType.confirm_field,
            reviewer=reviewer,
            note=note,
            before_value=before,
            after_value=after,
        )
    )
    audit.record(
        session,
        "field_reviewed",
        actor=reviewer,
        shipment_id=doc.shipment_id,
        document_id=doc.id,
        entity_type="field",
        entity_id=field.id,
        details={
            "action": action,
            "field_path": field.field_path,
            "review_status": field.review_status.value,
        },
    )
    session.commit()
    return get_field(session, field.id)


# --- Exceptions (AC-37) ---


def review_exception(
    session: Session,
    exception_id: str,
    reviewer: str,
    status: str,
    note: str | None,
    reason: str | None,
) -> dict[str, Any]:
    exc = session.get(ShipmentException, exception_id)
    if exc is None:
        raise NotFoundError("Exception not found")
    target = ExceptionStatus(status)
    current = exc.status
    if target not in TRANSITIONS[current]:
        raise ConflictError(
            f"Cannot change an exception from {current.value} to {target.value}",
            code="invalid_transition",
        )
    if target == ExceptionStatus.dismissed and _blank(reason):
        raise UnprocessableError("Dismissing needs a reason", code="reason_required")
    if current in CLOSED and target == ExceptionStatus.open and _blank(note):
        raise UnprocessableError("Reopening needs a note", code="note_required")
    exc.status = target
    exc.reviewer = reviewer
    exc.status_changed_at = utcnow()
    if target == ExceptionStatus.dismissed:
        exc.dismiss_reason = (reason or "").strip()
    elif target == ExceptionStatus.open:
        exc.dismiss_reason = None
    if target == ExceptionStatus.resolved or note:
        exc.resolution_note = note
    session.add(
        ReviewAction(
            shipment_id=exc.shipment_id,
            target_type="exception",
            target_id=exc.id,
            action_type=ReviewActionType.change_exception_status,
            reviewer=reviewer,
            note=note if target != ExceptionStatus.dismissed else reason,
            before_value=current.value,
            after_value=target.value,
        )
    )
    audit.record(
        session,
        "exception_status_changed",
        actor=reviewer,
        shipment_id=exc.shipment_id,
        document_id=exc.document_id,
        entity_type="exception",
        entity_id=exc.id,
        details={"from": current.value, "to": target.value, "source_changed": exc.source_changed},
    )
    session.commit()
    return exception_dict(exc)


# --- Approval (AC-41) ---


def approve_shipment(
    session: Session, shipment_id: str, reviewer: str, note: str | None
) -> dict[str, Any]:
    shipment = get_shipment_model(session, shipment_id)
    if not shipment.documents:
        raise ConflictError("A shipment without documents cannot be approved", code="no_documents")
    open_count = (
        session.scalar(
            select(func.count())
            .select_from(ShipmentException)
            .where(
                ShipmentException.shipment_id == shipment_id,
                ShipmentException.status.in_([ExceptionStatus.open, ExceptionStatus.in_review]),
            )
        )
        or 0
    )
    if open_count:
        raise ConflictError(
            f"{open_count} exception(s) are still open or in review", code="open_exceptions"
        )
    blocking = [d for d in shipment.documents if d.status in BLOCKING_DOCUMENT_STATUSES]
    if blocking:
        states = ", ".join(sorted({d.status.value for d in blocking}))
        raise ConflictError(
            f"{len(blocking)} document(s) not ready ({states})", code="documents_not_ready"
        )
    before = shipment.status.value
    shipment.status = ShipmentStatus.approved
    session.add(
        ReviewAction(
            shipment_id=shipment_id,
            target_type="shipment",
            target_id=shipment_id,
            action_type=ReviewActionType.approve_shipment,
            reviewer=reviewer,
            note=note,
            before_value=before,
            after_value=ShipmentStatus.approved.value,
        )
    )
    audit.record(
        session,
        "shipment_approved",
        actor=reviewer,
        shipment_id=shipment_id,
        entity_type="shipment",
        entity_id=shipment_id,
        details={"documents": len(shipment.documents)},
    )
    session.commit()
    return shipment_dict(shipment, with_documents=True)


# --- Reprocess (AC-11, AC-40, AC-72) ---


def reprocess_document(
    session: Session, document_id: str, requested_by: str, force_ocr: bool
) -> dict[str, Any]:
    doc = session.get(Document, document_id)
    if doc is None:
        raise NotFoundError("Document not found")
    active = session.scalar(
        select(ProcessingJob.id).where(
            ProcessingJob.document_id == document_id,
            ProcessingJob.status.in_(ACTIVE_JOB_STATUSES),
        )
    )
    if active is not None:
        raise ConflictError("The document already has an active job", code="job_active")
    job = ProcessingJob(
        document_id=document_id,
        status=JobStatus.queued,
        pipeline_version=PIPELINE_VERSION,
        reprocess=True,
        force_ocr=force_ocr,
    )
    session.add(job)
    doc.status = DocumentStatus.queued
    doc.failure_reason = None
    session.flush()
    audit.record(
        session,
        "document_reprocess_requested",
        actor=requested_by,
        shipment_id=doc.shipment_id,
        document_id=doc.id,
        job_id=job.id,
        details={"force_ocr": force_ocr},
    )
    audit.record(
        session,
        "job_enqueued",
        shipment_id=doc.shipment_id,
        document_id=doc.id,
        job_id=job.id,
        details={"reprocess": True},
    )
    session.commit()
    return get_job(session, job.id)


# --- Document delete (AC-71) ---


def delete_document(
    session: Session, storage: LocalStorage, document_id: str, reviewer: str, reason: str
) -> dict[str, Any]:
    doc = session.get(Document, document_id)
    if doc is None:
        raise NotFoundError("Document not found")
    if doc.status not in DELETABLE_DOCUMENT_STATUSES:
        raise ConflictError(
            f"Only failed or rejected documents can be deleted; this one is {doc.status.value}",
            code="document_not_deletable",
        )
    stored_name, shipment_id = doc.stored_name, doc.shipment_id
    audit.record(
        session,
        "document_deleted",
        actor=reviewer,
        shipment_id=shipment_id,
        document_id=doc.id,
        entity_type="document",
        entity_id=doc.id,
        details={"reason": reason, "status": doc.status.value, "sha256": doc.sha256},
    )
    session.delete(doc)
    session.commit()
    try:
        storage.delete(stored_name)
    except OSError:
        log_event(logger, "file_delete_failed", logging.WARNING, document_id=document_id)
    return {"id": document_id, "deleted": True}


# --- Audit (AC-42, AC-43) ---


def list_audit(session: Session, shipment_id: str, limit: int, offset: int) -> dict[str, Any]:
    """Audit history is kept after deletion, so a deleted shipment's events stay readable."""
    base = select(AuditEvent).where(AuditEvent.shipment_id == shipment_id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = session.scalars(
        base.order_by(AuditEvent.created_at, AuditEvent.id).limit(limit).offset(offset)
    )
    items = [audit_dict(e) for e in rows]
    return {"items": items, "total": int(total), "limit": limit, "offset": offset}


def audit_dict(e: AuditEvent) -> dict[str, Any]:
    """One audit event as served by the API. `details` holds identifiers and metadata only
    (AC-44), so the same shape is safe for the per-shipment and global listings."""
    return {
        "id": e.id,
        "event_type": e.event_type,
        "actor": e.actor,
        "shipment_id": e.shipment_id,
        "document_id": e.document_id,
        "job_id": e.job_id,
        "entity_type": e.entity_type,
        "entity_id": e.entity_id,
        "details": e.details,
        "created_at": e.created_at,
    }


def list_recent_audit(session: Session, limit: int, offset: int) -> dict[str, Any]:
    """All audit events across shipments, newest first (AC-86). Read-only."""
    total = session.scalar(select(func.count()).select_from(AuditEvent)) or 0
    rows = session.scalars(
        select(AuditEvent)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return {
        "items": [audit_dict(e) for e in rows],
        "total": int(total),
        "limit": limit,
        "offset": offset,
    }
