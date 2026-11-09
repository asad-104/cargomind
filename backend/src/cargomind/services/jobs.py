"""Job and queue read models plus user cancellation (spec AC-63)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from cargomind.db.enums import DocumentStatus, JobStatus
from cargomind.db.models import Document, ProcessingJob
from cargomind.db.types import utcnow
from cargomind.services import audit
from cargomind.services.container import WorkerStatus
from cargomind.services.errors import ConflictError, NotFoundError


def _job_dict(job: ProcessingJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "document_id": job.document_id,
        "status": job.status.value,
        "attempts": job.attempts,
        "pause_reason": job.pause_reason,
        "resume_at": job.not_before,
        "claimed_at": job.claimed_at,
        "finished_at": job.finished_at,
        "error_code": job.error_code,
        "pipeline_version": job.pipeline_version,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
    }


def list_jobs(
    session: Session, status: JobStatus | None, limit: int, offset: int
) -> list[dict[str, Any]]:
    stmt = select(ProcessingJob).order_by(ProcessingJob.created_at.desc(), ProcessingJob.id)
    if status is not None:
        stmt = stmt.where(ProcessingJob.status == status)
    return [_job_dict(j) for j in session.scalars(stmt.limit(limit).offset(offset))]


def get_job(session: Session, job_id: str) -> dict[str, Any]:
    job = session.get(ProcessingJob, job_id)
    if job is None:
        raise NotFoundError("Job not found")
    return _job_dict(job)


def cancel_job(session: Session, job_id: str) -> dict[str, Any]:
    """Cancel a queued job. Any other status → 409, job unchanged."""
    now = utcnow()
    row = session.execute(
        update(ProcessingJob)
        .where(ProcessingJob.id == job_id, ProcessingJob.status == JobStatus.queued)
        .values(status=JobStatus.cancelled, finished_at=now, updated_at=now)
        .returning(ProcessingJob.document_id)
        .execution_options(synchronize_session=False)
    ).first()
    if row is None:
        session.rollback()
        job = session.get(ProcessingJob, job_id)
        if job is None:
            raise NotFoundError("Job not found")
        raise ConflictError(
            f"Only queued jobs can be cancelled; job is {job.status.value}", code="job_not_queued"
        )
    (document_id,) = row
    session.execute(
        update(Document)
        .where(Document.id == document_id)
        .values(status=DocumentStatus.uploaded, updated_at=now)
    )
    doc = session.get(Document, document_id)
    audit.record(
        session,
        "job_cancelled",
        actor="user",
        shipment_id=doc.shipment_id if doc else None,
        document_id=document_id,
        job_id=job_id,
    )
    session.commit()
    return get_job(session, job_id)


def queue_overview(session: Session, worker: WorkerStatus, limit: int = 100) -> dict[str, Any]:
    counts = {s.value: 0 for s in JobStatus}
    for status, count in session.execute(
        select(ProcessingJob.status, func.count()).group_by(ProcessingJob.status)
    ):
        counts[status.value] = int(count)
    running = session.scalar(
        select(ProcessingJob.id).where(ProcessingJob.status == JobStatus.running).limit(1)
    )
    paused_rows = session.scalars(
        select(ProcessingJob)
        .where(ProcessingJob.status == JobStatus.paused)
        .order_by(ProcessingJob.updated_at)
        .limit(limit)
    ).all()
    resume_times = [j.not_before for j in paused_rows if j.not_before is not None]
    next_resume: datetime | None = min(resume_times) if resume_times else None
    return {
        "worker": {"state": worker.state},
        "counts": counts,
        "running_job_id": running,
        "paused": [
            {
                "job_id": j.id,
                "document_id": j.document_id,
                "pause_reason": j.pause_reason,
                "resume_at": j.not_before,
            }
            for j in paused_rows
        ],
        "next_resume_at": next_resume,
    }
