"""Shipment CRUD (spec §5, AC-43, AC-62)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from cargomind.adapters.storage.local import LocalStorage
from cargomind.db.enums import ACTIVE_JOB_STATUSES, JobStatus
from cargomind.db.models import Document, ProcessingJob, Shipment
from cargomind.db.types import utcnow
from cargomind.logging_config import log_event
from cargomind.services import audit
from cargomind.services.errors import ConflictError, NotFoundError

logger = logging.getLogger(__name__)

EDITABLE_FIELDS = ("name", "reference", "notes")


def document_dict(doc: Document) -> dict[str, Any]:
    return {
        "id": doc.id,
        "shipment_id": doc.shipment_id,
        "original_filename": doc.original_filename,
        "detected_type": doc.detected_type.value,
        "size_bytes": doc.size_bytes,
        "sha256": doc.sha256,
        "page_count": doc.page_count,
        "status": doc.status.value,
        "failure_reason": doc.failure_reason,
        "doc_type": doc.doc_type.value if doc.doc_type else None,
        "classification_method": (
            doc.classification_method.value if doc.classification_method else None
        ),
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
    }


def shipment_dict(shipment: Shipment, *, with_documents: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": shipment.id,
        "name": shipment.name,
        "reference": shipment.reference,
        "notes": shipment.notes,
        "status": shipment.status.value,
        "created_at": shipment.created_at,
        "updated_at": shipment.updated_at,
    }
    if with_documents:
        data["documents"] = [
            document_dict(d) for d in sorted(shipment.documents, key=lambda d: d.created_at)
        ]
    return data


def get_shipment_model(session: Session, shipment_id: str) -> Shipment:
    shipment = session.get(Shipment, shipment_id)
    if shipment is None:
        raise NotFoundError("Shipment not found")
    return shipment


def create_shipment(
    session: Session, name: str, reference: str | None, notes: str | None
) -> dict[str, Any]:
    shipment = Shipment(name=name.strip(), reference=reference, notes=notes)
    session.add(shipment)
    session.flush()
    audit.record(
        session,
        "shipment_created",
        actor="user",
        shipment_id=shipment.id,
        entity_type="shipment",
        entity_id=shipment.id,
    )
    session.commit()
    return shipment_dict(shipment, with_documents=True)


def list_shipments(session: Session, limit: int, offset: int) -> list[dict[str, Any]]:
    stmt = select(Shipment).order_by(Shipment.created_at.desc(), Shipment.id)
    return [shipment_dict(s) for s in session.scalars(stmt.limit(limit).offset(offset))]


def get_shipment(session: Session, shipment_id: str) -> dict[str, Any]:
    return shipment_dict(get_shipment_model(session, shipment_id), with_documents=True)


def update_shipment(session: Session, shipment_id: str, changes: dict[str, Any]) -> dict[str, Any]:
    shipment = get_shipment_model(session, shipment_id)
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    for key, value in changes.items():
        if key not in EDITABLE_FIELDS:
            continue
        if key == "name" and isinstance(value, str):
            value = value.strip()
        current = getattr(shipment, key)
        if current != value:
            before[key] = current
            after[key] = value
            setattr(shipment, key, value)
    if after:
        audit.record(
            session,
            "shipment_updated",
            actor="user",
            shipment_id=shipment.id,
            entity_type="shipment",
            entity_id=shipment.id,
            details={"before": before, "after": after},
        )
    session.commit()
    return shipment_dict(shipment, with_documents=True)


def delete_shipment(session: Session, storage: LocalStorage, shipment_id: str) -> dict[str, Any]:
    """Delete a shipment, its documents and files. Audit events remain (AC-43)."""
    shipment = get_shipment_model(session, shipment_id)
    doc_ids = [d.id for d in shipment.documents]
    stored_names = [d.stored_name for d in shipment.documents]
    if doc_ids:
        running = session.scalar(
            select(func.count())
            .select_from(ProcessingJob)
            .where(
                ProcessingJob.document_id.in_(doc_ids), ProcessingJob.status == JobStatus.running
            )
        )
        if running:
            raise ConflictError(
                "A document of this shipment is being processed; retry when it finishes",
                code="job_running",
            )
        now = utcnow()
        cancelled = session.execute(
            update(ProcessingJob)
            .where(
                ProcessingJob.document_id.in_(doc_ids),
                ProcessingJob.status.in_(ACTIVE_JOB_STATUSES),
            )
            .values(status=JobStatus.cancelled, finished_at=now, updated_at=now)
            .returning(ProcessingJob.id, ProcessingJob.document_id)
            .execution_options(synchronize_session=False)
        ).all()
        for job_id, document_id in cancelled:
            audit.record(
                session,
                "job_cancelled",
                actor="user",
                shipment_id=shipment_id,
                document_id=document_id,
                job_id=job_id,
                details={"reason": "shipment_deleted"},
            )
    for doc in shipment.documents:
        audit.record(
            session,
            "document_deleted",
            actor="user",
            shipment_id=shipment_id,
            document_id=doc.id,
            entity_type="document",
            entity_id=doc.id,
            details={"sha256": doc.sha256},
        )
    audit.record(
        session,
        "shipment_deleted",
        actor="user",
        shipment_id=shipment_id,
        entity_type="shipment",
        entity_id=shipment_id,
        details={"documents": len(doc_ids)},
    )
    session.delete(shipment)
    session.commit()
    files_deleted = 0
    for name in stored_names:
        try:
            storage.delete(name)
            files_deleted += 1
        except OSError:
            log_event(logger, "file_delete_failed", logging.WARNING, shipment_id=shipment_id)
    return {
        "id": shipment_id,
        "deleted": True,
        "documents_deleted": len(doc_ids),
        "files_deleted": files_deleted,
    }
