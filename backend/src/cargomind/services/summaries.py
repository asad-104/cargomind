"""Read models for the Shipments screens (spec AC-89, AC-90): shipment summaries with counts,
and a shipment's live queue with honest wait estimates. Read-only: nothing here writes.

The wait estimate is arithmetic on the configured provider limits, never a prediction: one
model request per page (classification is rule-based for most documents), paced by the
primary model's requests-per-minute limit and the overall pacing floor. The response states
that basis. Retries, cache hits and pauses change the real time, so the estimate is
labelled "about" in the UI, and none is given when the queue cannot move (no model
configured, worker not running, or a pause without a resume time).
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from cargomind.config import Settings
from cargomind.db.enums import ExceptionStatus, JobStatus, ShipmentStatus
from cargomind.db.models import (
    AuditEvent,
    Document,
    ProcessingJob,
    Shipment,
    ShipmentException,
)
from cargomind.services.container import WorkerStatus
from cargomind.services.shipments import get_shipment_model, shipment_dict

#: Written only by backend/scripts/seed_synthetic_examples.py (never through the API), so
#: a shipment carries the "Synthetic example" label only if that script created it.
SYNTHETIC_EVENT = "synthetic_example_seeded"
#: Written only by the seed script's failure fixture: a page failed by a fake model's
#: unusable output (the UI labels it "Simulated failure (fixture)").
SIMULATED_FAILURE_EVENT = "fixture_simulated_failure"
SEED_EVENTS = (SYNTHETIC_EVENT, SIMULATED_FAILURE_EVENT)
OPEN_EXCEPTIONS = (ExceptionStatus.open, ExceptionStatus.in_review)
#: Pauses that hold every job until a known time (provider limits, budget, breaker).
TIMED_GLOBAL_PAUSES = frozenset(
    {
        "daily_quota_exhausted",
        "rate_limited",
        "budget_exhausted",
        "model_unavailable",
        "provider_quota",
    }
)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _summaries(session: Session, shipments: list[Shipment]) -> list[dict[str, Any]]:
    ids = [s.id for s in shipments]
    if not ids:
        return []
    docs: dict[str, dict[str, int]] = {i: {} for i in ids}
    for sid, status, n in session.execute(
        select(Document.shipment_id, Document.status, func.count())
        .where(Document.shipment_id.in_(ids))
        .group_by(Document.shipment_id, Document.status)
    ):
        docs[sid][status.value] = int(n)
    exceptions = dict(
        session.execute(
            select(ShipmentException.shipment_id, func.count())
            .where(
                ShipmentException.shipment_id.in_(ids),
                ShipmentException.status.in_(OPEN_EXCEPTIONS),
            )
            .group_by(ShipmentException.shipment_id)
        ).all()
    )
    activity = dict(
        session.execute(
            select(AuditEvent.shipment_id, func.max(AuditEvent.created_at))
            .where(AuditEvent.shipment_id.in_(ids), AuditEvent.event_type.not_in(SEED_EVENTS))
            .group_by(AuditEvent.shipment_id)
        ).all()
    )
    synthetic = set(
        session.scalars(
            select(AuditEvent.shipment_id).where(
                AuditEvent.shipment_id.in_(ids), AuditEvent.event_type == SYNTHETIC_EVENT
            )
        )
    )
    simulated = set(
        session.scalars(
            select(AuditEvent.shipment_id).where(
                AuditEvent.shipment_id.in_(ids), AuditEvent.event_type == SIMULATED_FAILURE_EVENT
            )
        )
    )
    approvals: dict[str, tuple[str, datetime]] = {}
    for approved_sid, actor, at in session.execute(
        select(AuditEvent.shipment_id, AuditEvent.actor, AuditEvent.created_at)
        .where(AuditEvent.shipment_id.in_(ids), AuditEvent.event_type == "shipment_approved")
        .order_by(AuditEvent.created_at)
    ):
        if approved_sid is not None:
            approvals[approved_sid] = (actor, at)  # the latest approval wins
    out = []
    for s in shipments:
        # Seeding is not activity: a seeded shipment shows its recorded run's last event.
        last = _as_utc(activity.get(s.id)) or _as_utc(s.updated_at)
        approval = approvals.get(s.id) if s.status == ShipmentStatus.approved else None
        out.append(
            {
                **shipment_dict(s),
                "documents_total": sum(docs[s.id].values()),
                "documents_by_status": docs[s.id],
                "exceptions_open": int(exceptions.get(s.id, 0)),
                "last_activity_at": last,
                "synthetic_example": s.id in synthetic,
                "simulated_failure_fixture": s.id in simulated,
                "approved_by": approval[0] if approval else None,
                "approved_at": approval[1] if approval else None,
            }
        )
    return out


def shipment_summaries(
    session: Session,
    status: ShipmentStatus | None,
    q: str | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    stmt = select(Shipment)
    if status is not None:
        stmt = stmt.where(Shipment.status == status)
    if q and q.strip():
        pattern = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Shipment.name).like(pattern),
                func.lower(func.coalesce(Shipment.reference, "")).like(pattern),
            )
        )
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        session.scalars(
            stmt.order_by(Shipment.updated_at.desc(), Shipment.id).limit(limit).offset(offset)
        )
    )
    return {
        "items": _summaries(session, rows),
        "total": int(total),
        "limit": limit,
        "offset": offset,
    }


def shipment_summary(session: Session, shipment_id: str) -> dict[str, Any]:
    return _summaries(session, [get_shipment_model(session, shipment_id)])[0]


def _seconds_per_request(settings: Settings) -> float:
    per_minute = 60.0 / max(settings.gemini_primary_rpm, 1)
    floor = 1.0 / settings.model_rate_limit_rps if settings.model_rate_limit_rps > 0 else 0.0
    return max(per_minute, floor)


def shipment_queue(
    session: Session,
    settings: Settings,
    worker: WorkerStatus,
    shipment_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """The newest job of each of the shipment's documents, with its place in the queue."""
    shipment = get_shipment_model(session, shipment_id)
    now = now or datetime.now(UTC)
    # Worker claim order (services/queue.py): queued jobs by creation time, then ID.
    queued = list(
        session.execute(
            select(ProcessingJob.id, ProcessingJob.not_before, Document.page_count)
            .join(Document, Document.id == ProcessingJob.document_id)
            .where(ProcessingJob.status == JobStatus.queued)
            .order_by(ProcessingJob.created_at, ProcessingJob.id)
        ).all()
    )
    running = session.execute(
        select(ProcessingJob.id, Document.page_count)
        .join(Document, Document.id == ProcessingJob.document_id)
        .where(ProcessingJob.status == JobStatus.running)
    ).all()
    paused = list(
        session.execute(
            select(ProcessingJob.pause_reason, ProcessingJob.not_before).where(
                ProcessingJob.status == JobStatus.paused
            )
        ).all()
    )
    blocked: str | None = None
    hold_until: datetime | None = None
    if not settings.model_configured:
        blocked = "model_unconfigured"
    elif worker.state != "running":
        blocked = f"worker_{worker.state}"
    else:
        for reason, until in paused:
            until = _as_utc(until)
            if reason in TIMED_GLOBAL_PAUSES and until is not None and until > now:
                hold_until = max(hold_until or until, until)
            elif reason not in TIMED_GLOBAL_PAUSES:
                blocked = blocked or reason
    per_request = _seconds_per_request(settings)
    pages_running = sum(pages or 1 for _, pages in running)
    position: dict[str, tuple[int, int]] = {}
    pages_ahead = pages_running
    for index, (job_id, _, pages) in enumerate(queued, start=1):
        pages_ahead += pages or 1
        position[job_id] = (index + len(running), pages_ahead)

    latest = (
        select(ProcessingJob.document_id, func.max(ProcessingJob.created_at).label("at"))
        .join(Document, Document.id == ProcessingJob.document_id)
        .where(Document.shipment_id == shipment.id)
        .group_by(ProcessingJob.document_id)
        .subquery()
    )
    jobs = {
        j.document_id: j
        for j in session.scalars(
            select(ProcessingJob).join(
                latest,
                (ProcessingJob.document_id == latest.c.document_id)
                & (ProcessingJob.created_at == latest.c.at),
            )
        )
    }
    documents = []
    for doc in sorted(shipment.documents, key=lambda d: (d.created_at, d.id)):
        job = jobs.get(doc.id)
        place = position.get(job.id) if job is not None and job.status == JobStatus.queued else None
        estimate: int | None = None
        if job is not None and job.status in (JobStatus.queued, JobStatus.running) and not blocked:
            pages = place[1] if place else (doc.page_count or 1)
            wait = pages * per_request
            if hold_until is not None:
                wait += (hold_until - now).total_seconds()
            estimate = math.ceil(wait)
        documents.append(
            {
                "document_id": doc.id,
                "document_status": doc.status.value,
                "failure_reason": doc.failure_reason,
                "page_count": doc.page_count,
                "job_id": job.id if job else None,
                "job_status": job.status.value if job else None,
                "position": place[0] if place else None,
                "pages_ahead": place[1] - (doc.page_count or 1) if place else None,
                "pause_reason": job.pause_reason if job else None,
                "resume_at": _as_utc(job.not_before) if job else None,
                "error_code": job.error_code if job else None,
                "estimated_wait_seconds": estimate,
                "updated_at": _as_utc(job.updated_at) if job else _as_utc(doc.updated_at),
            }
        )
    return {
        "worker": {"state": worker.state},
        "model": {
            "configured": settings.model_configured,
            "requests_per_minute": settings.gemini_primary_rpm,
            "seconds_per_request": round(per_request, 2),
        },
        "blocked_reason": blocked,
        "held_until": hold_until,
        "basis": (
            "one model request per page, paced at the primary model's requests-per-minute "
            "limit; retries, cache hits and pauses change the real time"
        ),
        "documents": documents,
    }
