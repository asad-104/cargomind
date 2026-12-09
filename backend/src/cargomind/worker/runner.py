"""Single in-process worker started in the FastAPI lifespan (ADR 0004).

One job at a time: the loop claims a job atomically, runs the injected handler
in a thread, and records the outcome. A handler exception fails only that job
(spec AC-13). Paused jobs with a resume time are re-queued when it passes.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from cargomind.logging_config import job_id_var, log_event
from cargomind.services import queue
from cargomind.services.container import WorkerStatus
from cargomind.services.resource_errors import (
    DATABASE_BUSY_RETRY_SECONDS,
    STORAGE_FULL_RETRY_SECONDS,
    is_database_busy,
    is_storage_full,
)
from cargomind.worker.handlers import Failed, Handler, JobContext, Outcome, Paused, Succeeded

logger = logging.getLogger(__name__)

#: Attempts to record a job's outcome when the database is briefly locked; each attempt
#: already waits up to SQLite's busy timeout (5 s).
RECORD_ATTEMPTS = 4
RECORD_BACKOFF_SECONDS = 0.5


def resource_outcome(exc: BaseException) -> Paused | None:
    """A locked database or a full disk pauses the job and retries it later; it is not a
    failure of the document (docs/failure-modes.md)."""
    now = datetime.now(UTC)
    if is_database_busy(exc):
        return Paused("database_busy", now + timedelta(seconds=DATABASE_BUSY_RETRY_SECONDS))
    if is_storage_full(exc):
        return Paused("storage_full", now + timedelta(seconds=STORAGE_FULL_RETRY_SECONDS))
    return None


class Worker:
    def __init__(
        self, session_factory: sessionmaker[Session], handler: Handler, poll_seconds: float
    ) -> None:
        self._session_factory = session_factory
        self._handler = handler
        self._poll_seconds = poll_seconds
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    @property
    def status(self) -> WorkerStatus:
        if self._task is not None and not self._task.done():
            return WorkerStatus(state="running")
        return WorkerStatus(state="stopped")

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._task = asyncio.create_task(self._run(), name="cargomind-worker")
        log_event(logger, "worker_started")

    def notify(self) -> None:
        """Wake the loop after an enqueue; safe to call from any thread."""
        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._wake.set)

    async def stop(self, grace_seconds: float = 10.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._task is not None:
            with contextlib.suppress(TimeoutError, asyncio.CancelledError):
                await asyncio.wait_for(self._task, grace_seconds)
        log_event(logger, "worker_stopped")

    async def _run(self) -> None:
        while not self._stop.is_set():
            # Clear before the tick so an enqueue during the tick is not lost.
            self._wake.clear()
            try:
                worked = await asyncio.to_thread(self._tick)
            except Exception:  # the loop must survive any error
                logger.exception(
                    "worker_tick_error", extra={"fields": {"event": "worker_tick_error"}}
                )
                worked = False
            if worked:
                continue
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), self._poll_seconds)

    def _tick(self) -> bool:
        """Resume due jobs, then claim and run at most one job. Returns True if a job ran."""
        with self._session_factory() as session:
            queue.resume_due(session)
            claimed = queue.claim_next(session)
        if claimed is None:
            return False
        token = job_id_var.set(claimed.job_id)
        try:
            log_event(
                logger, "job_started", document_id=claimed.document_id, attempt=claimed.attempts
            )
            ctx = JobContext(claimed.job_id, claimed.document_id, claimed.attempts)
            try:
                outcome: Outcome = self._handler(ctx)
            except Exception as exc:  # noqa: BLE001 - isolate handler failures
                paused = resource_outcome(exc)
                outcome = paused or Failed(error_code=f"handler_error:{type(exc).__name__}"[:64])
                log_event(
                    logger,
                    "job_handler_error",
                    logging.WARNING if paused else logging.ERROR,
                    document_id=claimed.document_id,
                    error_type=type(exc).__name__,
                    pause_reason=paused.reason if paused else None,
                )
            self._record_with_retry(claimed, outcome)
        finally:
            job_id_var.reset(token)
        return True

    def _record_with_retry(self, claimed: queue.ClaimedJob, outcome: Outcome) -> None:
        """Record the outcome, retrying while the database is briefly locked. If it still
        cannot be written, the job stays `running` and is re-queued at the next start (AC-10)."""
        for attempt in range(1, RECORD_ATTEMPTS + 1):
            try:
                self._record(claimed, outcome)
                return
            except SQLAlchemyError as exc:
                if attempt == RECORD_ATTEMPTS or not is_database_busy(exc):
                    log_event(
                        logger,
                        "job_outcome_unrecorded",
                        logging.ERROR,
                        document_id=claimed.document_id,
                        error_type=type(exc).__name__,
                    )
                    raise
                time.sleep(RECORD_BACKOFF_SECONDS * attempt)

    def _record(self, claimed: queue.ClaimedJob, outcome: Outcome) -> None:
        with self._session_factory() as session:
            if isinstance(outcome, Succeeded):
                queue.mark_succeeded(session, claimed.job_id, claimed.document_id)
                event, fields = "job_succeeded", {}
            elif isinstance(outcome, Paused):
                queue.mark_paused(
                    session, claimed.job_id, claimed.document_id, outcome.reason, outcome.resume_at
                )
                event = "job_paused"
                fields = {
                    "pause_reason": outcome.reason,
                    "resume_at": outcome.resume_at.isoformat() if outcome.resume_at else None,
                }
            else:
                queue.mark_failed(session, claimed.job_id, claimed.document_id, outcome.error_code)
                event, fields = "job_failed", {"error_code": outcome.error_code}
        log_event(logger, event, logging.INFO, document_id=claimed.document_id, **fields)
