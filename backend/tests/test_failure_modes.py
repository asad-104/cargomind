"""Failure modes without an existing test (Phase 6 B.1; docs/failure-modes.md).

- The model API is unreachable (connection refused) through the real Gemini adapter.
- The SQLite database stays locked past the busy timeout: API and worker.
- The disk is full: while an upload streams, while its row is written, and in the worker.
- The process dies in the middle of a job: completed pages are kept and not re-requested.

No network: the Gemini adapter runs on httpx.MockTransport, other tests on the fake model.
"""

from __future__ import annotations

import contextlib
import errno
import sqlite3
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from cargomind.adapters.model.base import ChatRequest, ChatResult
from cargomind.adapters.model.fake import FakeModelAdapter
from cargomind.adapters.model.gemini import GeminiAdapter
from cargomind.adapters.storage.local import LocalStorage
from cargomind.db import session as db_session_module
from cargomind.db.enums import JobStatus
from cargomind.db.models import AuditEvent, Document, ExtractedField, ModelCall, ProcessingJob
from cargomind.services import ingestion, queue
from cargomind.services.resource_errors import is_database_busy, is_storage_full
from cargomind.worker.handlers import JobContext, Paused, Succeeded
from cargomind.worker.runner import Worker, resource_outcome
from tests.conftest import (
    ClientFactory,
    SettingsFactory,
    assert_error_shape,
    create_shipment,
    upload,
    wait_for,
)
from tests.helpers.fake_model import HonestFake, page_text_of
from tests.helpers.files import make_pdf, make_text_pdf
from tests.test_page_routes import FALLBACK, PRIMARY, VERSIONS, GeminiFake, honest
from tests.test_pipeline_e2e import invoice_pages

pytestmark = pytest.mark.api


def _locked() -> OperationalError:
    return OperationalError("UPDATE x", {}, sqlite3.OperationalError("database is locked"))


def _disk_full_db() -> OperationalError:
    return OperationalError("INSERT x", {}, sqlite3.OperationalError("database or disk is full"))


def _enospc() -> OSError:
    return OSError(errno.ENOSPC, "No space left on device")


def _docs(client: TestClient, sid: str) -> list[dict[str, Any]]:
    return list(client.get(f"/api/v1/shipments/{sid}").json()["documents"])


# --- Classification of resource errors ---


def test_resource_errors_are_classified_through_the_exception_chain() -> None:
    assert is_database_busy(_locked())
    assert not is_database_busy(_disk_full_db())
    assert is_storage_full(_disk_full_db()) and is_storage_full(_enospc())
    wrapped = RuntimeError("wrapped")
    wrapped.__cause__ = _enospc()
    assert is_storage_full(wrapped)
    assert not is_storage_full(OSError(errno.EACCES, "denied"))
    assert resource_outcome(ValueError("bug")) is None
    busy = resource_outcome(_locked())
    full = resource_outcome(_enospc())
    assert busy is not None and busy.reason == "database_busy" and busy.resume_at
    assert full is not None and full.reason == "storage_full" and full.resume_at


# --- Model API unreachable ---


def test_model_api_unreachable_pauses_then_resumes(
    client_factory: ClientFactory, make_settings: SettingsFactory, db_session: Session
) -> None:
    down = {"value": True}
    answer = honest()

    def maybe_down(model: str, body: dict[str, Any]) -> Any:
        if down["value"]:
            raise httpx.ConnectError("connection refused")
        return answer(model, body)

    fake = GeminiFake(maybe_down)
    adapter = GeminiAdapter(
        base_url="https://gemini.example.invalid",
        api_key="k",
        model_id=PRIMARY,
        timeout_seconds=5,
        transport=httpx.MockTransport(fake),
    )
    settings = make_settings(
        worker_enabled=True,
        gemini_primary_model=PRIMARY,
        gemini_fallback_model=FALLBACK,
        model_unavailable_retry_seconds=1.0,
        **VERSIONS,
    )
    client = client_factory(settings, model_adapter=adapter)
    sid = create_shipment(client)
    doc_id = upload(client, sid, make_text_pdf(invoice_pages()), "inv.pdf").json()["id"]

    wait_for(lambda: _docs(client, sid)[0]["status"] == "paused", timeout=30)
    paused = client.get("/api/v1/queue").json()["paused"][0]
    assert paused["pause_reason"] == "model_unavailable" and paused["resume_at"]
    db_session.expire_all()
    assert (
        db_session.scalars(select(ExtractedField).where(ExtractedField.document_id == doc_id)).all()
        == []
    )
    calls = db_session.scalars(select(ModelCall).where(ModelCall.document_id == doc_id)).all()
    assert calls and {c.status.value for c in calls} == {"failed"}
    assert {c.http_status for c in calls} == {None}  # never reached the provider

    down["value"] = False  # the network comes back; the pause expires on its own
    wait_for(lambda: _docs(client, sid)[0]["status"] == "processed", timeout=30)


# --- Database locked past the busy timeout ---


@pytest.fixture
def short_busy_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db_session_module, "BUSY_TIMEOUT_MS", 200)


def _hold_write_lock(db_url: str) -> sqlite3.Connection:
    path = db_url.removeprefix("sqlite:///")
    holder = sqlite3.connect(path, timeout=1, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")  # takes the write lock; WAL readers still read
    return holder


def test_api_write_while_database_locked_returns_503_then_recovers(
    short_busy_timeout: None, client_factory: ClientFactory, make_settings: SettingsFactory
) -> None:
    settings = make_settings()
    client = client_factory(settings, raise_server_exceptions=False)
    holder = _hold_write_lock(settings.database_url)
    try:
        response = client.post("/api/v1/shipments", json={"name": "while locked"})
        assert_error_shape(response, 503, "database_busy")
        assert response.headers["retry-after"] == "30"
        assert client.get("/api/v1/health").status_code == 200  # reads still work (WAL)
    finally:
        holder.rollback()
        holder.close()
    assert client.post("/api/v1/shipments", json={"name": "after"}).status_code == 201


def test_worker_pauses_a_job_on_database_lock_and_disk_full(
    client_factory: ClientFactory, make_settings: SettingsFactory, db_session: Session
) -> None:
    errors = [_locked(), _enospc()]

    def handler(ctx: JobContext) -> Any:
        raise errors.pop(0)

    client = client_factory(make_settings(worker_enabled=True), handler=handler)
    sid = create_shipment(client)
    upload(client, sid, make_pdf(1, text="locked"), "a.pdf")
    upload(client, sid, make_pdf(1, text="full"), "b.pdf")
    wait_for(lambda: client.get("/api/v1/queue").json()["counts"]["paused"] == 2, timeout=20)
    reasons = sorted(p["pause_reason"] for p in client.get("/api/v1/queue").json()["paused"])
    assert reasons == ["database_busy", "storage_full"]
    db_session.expire_all()
    assert all(j.status == JobStatus.paused for j in db_session.scalars(select(ProcessingJob)))
    assert client.get("/api/v1/health").json()["worker"]["state"] == "running"


def test_worker_retries_recording_an_outcome_while_locked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker = Worker(session_factory=None, handler=lambda ctx: Succeeded(), poll_seconds=1)  # type: ignore[arg-type]
    attempts: list[int] = []

    def flaky(claimed: Any, outcome: Any) -> None:
        attempts.append(1)
        if len(attempts) < 3:
            raise _locked()

    monkeypatch.setattr(worker, "_record", flaky)
    monkeypatch.setattr("cargomind.worker.runner.RECORD_BACKOFF_SECONDS", 0.0)
    claimed = queue.ClaimedJob(job_id="j", document_id="d", attempts=1)
    worker._record_with_retry(claimed, Paused("x"))
    assert len(attempts) == 3

    attempts.clear()

    def always(claimed: Any, outcome: Any) -> None:
        attempts.append(1)
        raise _locked()

    monkeypatch.setattr(worker, "_record", always)
    with pytest.raises(OperationalError):
        worker._record_with_retry(claimed, Paused("x"))
    assert len(attempts) == 4  # bounded; the job is re-queued at the next start (AC-10)


# --- Disk full ---


class _FullFile:
    def __init__(self, path: Path) -> None:
        self._fh = path.open("wb")
        self.written = 0

    def write(self, data: bytes) -> int:
        if self.written + len(data) > 1024:
            raise _enospc()
        self.written += len(data)
        return self._fh.write(data)

    def close(self) -> None:
        self._fh.close()


def test_disk_full_while_upload_streams_returns_507_and_stores_nothing(
    client_factory: ClientFactory,
    make_settings: SettingsFactory,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = make_settings()
    client = client_factory(settings)
    sid = create_shipment(client)
    original = LocalStorage.open_temp

    def full_temp(self: LocalStorage) -> tuple[Path, Any]:
        path, fh = original(self)
        fh.close()
        return path, _FullFile(path)

    monkeypatch.setattr(LocalStorage, "open_temp", full_temp)
    response = upload(client, sid, make_pdf(3), "big.pdf")
    assert_error_shape(response, 507, "insufficient_storage")
    assert not any(settings.tmp_dir.glob("*")), "partial temp file left behind"
    assert not any(settings.uploads_dir.glob("*"))
    db_session.expire_all()
    assert db_session.scalars(select(Document)).all() == []
    (event,) = db_session.scalars(
        select(AuditEvent).where(AuditEvent.event_type == "upload_rejected")
    ).all()
    assert event.details["reason"] == "insufficient_storage"


def test_disk_full_while_recording_the_document_leaves_no_orphan_file(
    client_factory: ClientFactory,
    make_settings: SettingsFactory,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = make_settings()
    client = client_factory(settings, raise_server_exceptions=False)
    sid = create_shipment(client)

    def full(*args: Any, **kwargs: Any) -> Any:
        raise _disk_full_db()

    monkeypatch.setattr(ingestion, "_record_document", full)
    response = upload(client, sid, make_pdf(1), "a.pdf")
    assert_error_shape(response, 507, "insufficient_storage")
    assert not any(settings.uploads_dir.glob("*")), "orphan file in storage"
    assert not any(settings.tmp_dir.glob("*"))
    db_session.expire_all()
    assert db_session.scalars(select(Document)).all() == []


# --- Process dies mid-job ---


class SimulatedCrash(BaseException):
    """Not an Exception: nothing in the worker catches it, as with a killed process."""


def test_crash_mid_job_keeps_completed_pages_and_resumes_without_repeating_them(
    client_factory: ClientFactory, make_settings: SettingsFactory, db_session: Session
) -> None:
    settings = make_settings(worker_enabled=True)
    first_honest = HonestFake()

    def crash_on_page_two(request: ChatRequest) -> ChatResult:
        if "Invoice Total:" in page_text_of(request):
            raise SimulatedCrash
        return first_honest(request)

    first = client_factory(settings, model_adapter=FakeModelAdapter(crash_on_page_two))
    sid = create_shipment(first)
    doc_id = upload(first, sid, make_text_pdf(invoice_pages()), "inv.pdf").json()["id"]

    def page_one_done() -> bool:
        db_session.expire_all()
        return bool(
            db_session.scalars(
                select(ExtractedField).where(
                    ExtractedField.document_id == doc_id, ExtractedField.page_number == 1
                )
            ).first()
        )

    wait_for(page_one_done, timeout=20)
    wait_for(lambda: first.get("/api/v1/health").json()["worker"]["state"] == "stopped")
    db_session.expire_all()
    (job,) = db_session.scalars(select(ProcessingJob)).all()
    assert job.status == JobStatus.running  # stranded, as after a real crash
    with contextlib.suppress(SimulatedCrash):
        first.__exit__(None, None, None)

    second_honest = HonestFake()
    second = client_factory(settings, model_adapter=FakeModelAdapter(second_honest))
    wait_for(lambda: _docs(second, sid)[0]["status"] == "processed", timeout=30)
    requested = [page_text_of(r) for r in second_honest.requests]
    assert requested and all("Invoice Total:" in text for text in requested), (
        "page 1 was requested again after the restart"
    )
    db_session.expire_all()
    reset = db_session.scalars(
        select(AuditEvent).where(AuditEvent.event_type == "job_reset_on_startup")
    ).all()
    assert [e.job_id for e in reset] == [job.id]
