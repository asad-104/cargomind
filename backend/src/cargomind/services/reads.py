"""Read models: documents, exceptions, usage and health (spec AC-59, AC-60, AC-64, AC-70)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import case, func, select, text
from sqlalchemy.orm import Session

import cargomind
from cargomind.adapters.storage.local import LocalStorage
from cargomind.db.enums import ExceptionStatus, JobStatus, Severity
from cargomind.db.models import Document, ModelCall, ProcessingJob, ShipmentException
from cargomind.services.container import WorkerStatus
from cargomind.services.errors import NotFoundError
from cargomind.services.shipments import document_dict

MEDIA_TYPES = {"pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg"}


def get_document(session: Session, document_id: str) -> dict[str, Any]:
    doc = session.get(Document, document_id)
    if doc is None:
        raise NotFoundError("Document not found")
    return document_dict(doc)


def document_file(
    session: Session, storage: LocalStorage, document_id: str
) -> tuple[Path, str, str]:
    doc = session.get(Document, document_id)
    if doc is None:
        raise NotFoundError("Document not found")
    path = storage.path_for(doc.stored_name)
    if not path.exists():
        raise NotFoundError("Document file not found", code="file_missing")
    return path, MEDIA_TYPES[doc.detected_type.value], doc.stored_name


def list_exceptions(
    session: Session,
    status: ExceptionStatus | None,
    severity: Severity | None,
    limit: int,
    offset: int,
) -> list[dict[str, Any]]:
    stmt = select(ShipmentException).order_by(
        ShipmentException.created_at.desc(), ShipmentException.id
    )
    if status is not None:
        stmt = stmt.where(ShipmentException.status == status)
    if severity is not None:
        stmt = stmt.where(ShipmentException.severity == severity)
    return [
        {
            "id": e.id,
            "shipment_id": e.shipment_id,
            "document_id": e.document_id,
            "source_type": e.source_type.value,
            "source_id": e.source_id,
            "severity": e.severity.value,
            "status": e.status.value,
            "title": e.title,
            "explanation": e.explanation,
            "reviewer": e.reviewer,
            "status_changed_at": e.status_changed_at,
            "created_at": e.created_at,
        }
        for e in session.scalars(stmt.limit(limit).offset(offset))
    ]


def _month_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    return start, end


def usage(session: Session, monthly_budget: int, now: datetime | None = None) -> dict[str, Any]:
    """Computed only from the ModelCall table (ADR 0024). No rows → zeros from the query."""
    start, end = _month_bounds(now or datetime.now(UTC))
    known = (ModelCall.input_tokens.is_not(None)) & (ModelCall.output_tokens.is_not(None))
    row = session.execute(
        select(
            func.count(ModelCall.id),
            func.coalesce(func.sum(ModelCall.input_tokens), 0),
            func.coalesce(func.sum(ModelCall.output_tokens), 0),
            func.coalesce(func.sum(case((known, 0), else_=1)), 0),
        ).where(ModelCall.created_at >= start, ModelCall.created_at < end)
    ).one()
    requests, input_tokens, output_tokens, unknown = (int(v) for v in row)
    total = input_tokens + output_tokens
    return {
        "period_start": start,
        "period_end": end,
        "requests": requests,
        "requests_with_unknown_usage": unknown,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total,
        "monthly_token_budget": monthly_budget,
        "budget_remaining": max(monthly_budget - total, 0),
        "source": "model_calls",
    }


def health(session: Session, worker: WorkerStatus) -> dict[str, Any]:
    """No model call is made (AC-59)."""
    database_ok = True
    paused_jobs = 0
    reasons: dict[str, int] = {}
    try:
        session.execute(text("SELECT 1"))
        for reason, count in session.execute(
            select(ProcessingJob.pause_reason, func.count())
            .where(ProcessingJob.status == JobStatus.paused)
            .group_by(ProcessingJob.pause_reason)
        ):
            reasons[str(reason)] = int(count)
            paused_jobs += int(count)
    except Exception:  # noqa: BLE001 - health must report, not raise
        database_ok = False
    return {
        "status": "ok" if database_ok and worker.state != "stopped" else "degraded",
        "version": cargomind.__version__,
        "database": {"reachable": database_ok},
        "worker": {"state": worker.state, "paused_jobs": paused_jobs, "pause_reasons": reasons},
    }
