"""DB-backed job queue operations (ADR 0004).

All state transitions are single UPDATE statements guarded by the expected
current status, so concurrent callers cannot double-process a job.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from cargomind.db.enums import DocumentStatus, JobStatus
from cargomind.db.models import Document, ProcessingJob
from cargomind.db.types import utcnow
from cargomind.services import audit
from cargomind.services.versions import PIPELINE_VERSION

_DOC_STATUS_FOR_JOB = {
    JobStatus.queued: DocumentStatus.queued,
    JobStatus.running: DocumentStatus.processing,
    JobStatus.paused: DocumentStatus.paused,
    JobStatus.succeeded: DocumentStatus.processed,
    JobStatus.failed: DocumentStatus.failed,
    JobStatus.cancelled: DocumentStatus.uploaded,
}


@dataclass(frozen=True)
class ClaimedJob:
    job_id: str
    document_id: str
    attempts: int


def _sync_document(
    session: Session, document_id: str, job_status: JobStatus, failure_reason: str | None = None
) -> None:
    values: dict[str, object] = {
        "status": _DOC_STATUS_FOR_JOB[job_status],
        "updated_at": utcnow(),
    }
    if job_status == JobStatus.failed:
        values["failure_reason"] = failure_reason or "processing_failed"
    session.execute(update(Document).where(Document.id == document_id).values(**values))


def enqueue(session: Session, document_id: str, shipment_id: str) -> ProcessingJob:
    job = ProcessingJob(
        document_id=document_id, status=JobStatus.queued, pipeline_version=PIPELINE_VERSION
    )
    session.add(job)
    session.flush()
    audit.record(
        session, "job_enqueued", shipment_id=shipment_id, document_id=document_id, job_id=job.id
    )
    return job


def claim_next(session: Session, now: datetime | None = None) -> ClaimedJob | None:
    """Atomically claim the oldest eligible queued job (UPDATE … RETURNING)."""
    now = now or utcnow()
    next_id = (
        select(ProcessingJob.id)
        .where(
            ProcessingJob.status == JobStatus.queued,
            (ProcessingJob.not_before.is_(None)) | (ProcessingJob.not_before <= now),
        )
        .order_by(ProcessingJob.created_at, ProcessingJob.id)
        .limit(1)
        .scalar_subquery()
    )
    stmt = (
        update(ProcessingJob)
        .where(ProcessingJob.id == next_id, ProcessingJob.status == JobStatus.queued)
        .values(
            status=JobStatus.running,
            claimed_at=now,
            updated_at=now,
            attempts=ProcessingJob.attempts + 1,
            not_before=None,
            pause_reason=None,
        )
        .returning(ProcessingJob.id, ProcessingJob.document_id, ProcessingJob.attempts)
        .execution_options(synchronize_session=False)
    )
    row = session.execute(stmt).first()
    if row is None:
        session.rollback()
        return None
    job_id, document_id, attempts = row
    _sync_document(session, document_id, JobStatus.running)
    audit.record(
        session,
        "job_claimed",
        document_id=document_id,
        job_id=job_id,
        details={"attempt": attempts},
    )
    session.commit()
    return ClaimedJob(job_id=job_id, document_id=document_id, attempts=attempts)


def reset_stale_running(session: Session) -> list[str]:
    """On startup: every `running` job goes back to `queued` (spec AC-10)."""
    now = utcnow()
    rows = session.execute(
        update(ProcessingJob)
        .where(ProcessingJob.status == JobStatus.running)
        .values(status=JobStatus.queued, updated_at=now, claimed_at=None)
        .returning(ProcessingJob.id, ProcessingJob.document_id)
        .execution_options(synchronize_session=False)
    ).all()
    for job_id, document_id in rows:
        _sync_document(session, document_id, JobStatus.queued)
        audit.record(session, "job_reset_on_startup", document_id=document_id, job_id=job_id)
    session.commit()
    return [job_id for job_id, _ in rows]


def resume_due(session: Session, now: datetime | None = None) -> list[str]:
    """Re-queue paused jobs whose resume time has passed (spec AC-17 mechanics)."""
    now = now or utcnow()
    rows = session.execute(
        update(ProcessingJob)
        .where(
            ProcessingJob.status == JobStatus.paused,
            ProcessingJob.not_before.is_not(None),
            ProcessingJob.not_before <= now,
        )
        .values(status=JobStatus.queued, updated_at=now, not_before=None, pause_reason=None)
        .returning(ProcessingJob.id, ProcessingJob.document_id)
        .execution_options(synchronize_session=False)
    ).all()
    for job_id, document_id in rows:
        _sync_document(session, document_id, JobStatus.queued)
        audit.record(session, "job_resumed", document_id=document_id, job_id=job_id)
    session.commit()
    return [job_id for job_id, _ in rows]


def _finish(
    session: Session,
    job_id: str,
    document_id: str,
    status: JobStatus,
    event: str,
    *,
    pause_reason: str | None = None,
    not_before: datetime | None = None,
    error_code: str | None = None,
) -> bool:
    now = utcnow()
    values: dict[str, object] = {"status": status, "updated_at": now}
    if status == JobStatus.paused:
        values.update(pause_reason=pause_reason, not_before=not_before)
    else:
        values.update(finished_at=now, error_code=error_code)
    result = session.execute(
        update(ProcessingJob)
        .where(ProcessingJob.id == job_id, ProcessingJob.status == JobStatus.running)
        .values(**values)
        .returning(ProcessingJob.id)
        .execution_options(synchronize_session=False)
    ).first()
    if result is None:
        session.rollback()
        return False
    _sync_document(session, document_id, status, failure_reason=error_code)
    details: dict[str, object] = {}
    if pause_reason:
        details["pause_reason"] = pause_reason
    if not_before:
        details["resume_at"] = not_before.isoformat()
    if error_code:
        details["error_code"] = error_code
    audit.record(session, event, document_id=document_id, job_id=job_id, details=details)
    session.commit()
    return True


def mark_succeeded(session: Session, job_id: str, document_id: str) -> bool:
    return _finish(session, job_id, document_id, JobStatus.succeeded, "job_succeeded")


def mark_failed(session: Session, job_id: str, document_id: str, error_code: str) -> bool:
    return _finish(
        session, job_id, document_id, JobStatus.failed, "job_failed", error_code=error_code
    )


def mark_paused(
    session: Session, job_id: str, document_id: str, reason: str, resume_at: datetime | None
) -> bool:
    return _finish(
        session,
        job_id,
        document_id,
        JobStatus.paused,
        "job_paused",
        pause_reason=reason,
        not_before=resume_at,
    )


def count_running(session: Session) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(ProcessingJob)
            .where(ProcessingJob.status == JobStatus.running)
        )
        or 0
    )


def requeue_paused(session: Session, reason: str) -> list[str]:
    """Re-queue jobs paused for `reason` (used at startup when the condition has cleared)."""
    now = utcnow()
    rows = session.execute(
        update(ProcessingJob)
        .where(ProcessingJob.status == JobStatus.paused, ProcessingJob.pause_reason == reason)
        .values(status=JobStatus.queued, updated_at=now, not_before=None, pause_reason=None)
        .returning(ProcessingJob.id, ProcessingJob.document_id)
        .execution_options(synchronize_session=False)
    ).all()
    for job_id, document_id in rows:
        _sync_document(session, document_id, JobStatus.queued)
        audit.record(
            session,
            "job_resumed",
            document_id=document_id,
            job_id=job_id,
            details={"cleared": reason},
        )
    session.commit()
    return [job_id for job_id, _ in rows]
