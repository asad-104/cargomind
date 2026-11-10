"""Shipments, jobs, worker and queue through the API (AC-10, AC-12, AC-13, AC-43, AC-62, AC-63)."""

from __future__ import annotations

import threading
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from cargomind.config import Settings
from cargomind.db.enums import JobStatus
from cargomind.db.models import AuditEvent, Document, ExtractedField, ProcessingJob
from cargomind.db.session import make_engine, make_session_factory
from cargomind.db.types import utcnow
from cargomind.services import queue
from cargomind.worker.handlers import Failed, JobContext, Outcome, Paused, Succeeded
from tests.conftest import (
    ClientFactory,
    SettingsFactory,
    assert_error_shape,
    create_shipment,
    upload,
    wait_for,
)
from tests.helpers.files import make_pdf

pytestmark = pytest.mark.api


def _jobs(client: TestClient, **params: Any) -> list[dict[str, Any]]:
    response = client.get("/api/v1/jobs", params=params)
    assert response.status_code == 200, response.text
    return list(response.json())


def _upload_n(client: TestClient, sid: str, n: int) -> list[str]:
    return [upload(client, sid, make_pdf(1, text=f"doc {i}")).json()["id"] for i in range(n)]


# --- Shipments ---


def test_shipment_crud(client: TestClient, db_session: Session) -> None:
    created = client.post("/api/v1/shipments", json={"name": "  SHP-1 ", "reference": "PO-9"})
    assert created.status_code == 201
    sid = created.json()["id"]
    assert created.json()["name"] == "SHP-1" and created.json()["status"] == "open"
    assert [s["id"] for s in client.get("/api/v1/shipments").json()] == [sid]
    assert client.get(f"/api/v1/shipments/{sid}").json()["documents"] == []
    assert_error_shape(client.post("/api/v1/shipments", json={"name": "   "}), 422)
    assert_error_shape(client.get(f"/api/v1/shipments/{'0' * 32}"), 404, "not_found")
    events = db_session.query(AuditEvent).filter_by(event_type="shipment_created").all()
    assert [e.shipment_id for e in events] == [sid]


def test_patch_updates_metadata_and_audits(
    client: TestClient, db_session: Session
) -> None:  # AC-62
    sid = create_shipment(client, "before")
    response = client.patch(f"/api/v1/shipments/{sid}", json={"name": "after", "notes": "n"})
    assert response.status_code == 200 and response.json()["name"] == "after"
    (event,) = db_session.query(AuditEvent).filter_by(event_type="shipment_updated").all()
    assert event.details == {
        "before": {"name": "before", "notes": None},
        "after": {"name": "after", "notes": "n"},
    }


@pytest.mark.parametrize(
    "body", [{"status": "approved"}, {"name": "x", "status": "open"}, {"unknown": 1}, {"name": ""}]
)
def test_patch_rejects_status_and_unknown_fields(client: TestClient, body: dict[str, Any]) -> None:
    sid = create_shipment(client, "keep")
    assert_error_shape(client.patch(f"/api/v1/shipments/{sid}", json=body), 422, "validation_error")
    shipment = client.get(f"/api/v1/shipments/{sid}").json()
    assert shipment["name"] == "keep" and shipment["status"] == "open"


def test_delete_removes_files_keeps_audit(
    client: TestClient, settings: Settings, db_session: Session
) -> None:  # AC-43
    sid = create_shipment(client)
    doc_ids = _upload_n(client, sid, 2)
    assert len(list(settings.uploads_dir.iterdir())) == 2
    response = client.delete(f"/api/v1/shipments/{sid}")
    assert response.status_code == 200
    assert response.json() == {
        "id": sid,
        "deleted": True,
        "documents_deleted": 2,
        "files_deleted": 2,
    }
    assert list(settings.uploads_dir.iterdir()) == []
    assert_error_shape(client.get(f"/api/v1/shipments/{sid}"), 404)
    assert_error_shape(client.get(f"/api/v1/documents/{doc_ids[0]}"), 404)
    db_session.expire_all()
    assert db_session.query(Document).count() == 0
    assert db_session.query(ProcessingJob).count() == 0
    types = {e.event_type for e in db_session.query(AuditEvent).filter_by(shipment_id=sid)}
    assert {
        "shipment_created",
        "upload_accepted",
        "job_enqueued",
        "job_cancelled",
        "document_deleted",
        "shipment_deleted",
    } <= types


def test_delete_refused_while_job_running(client: TestClient, settings: Settings) -> None:
    sid = create_shipment(client)
    _upload_n(client, sid, 1)
    engine = make_engine(settings.database_url)
    with make_session_factory(engine)() as session:
        assert queue.claim_next(session) is not None
    engine.dispose()
    assert_error_shape(client.delete(f"/api/v1/shipments/{sid}"), 409, "job_running")


# --- Jobs ---


def test_jobs_list_get_and_cancel(client: TestClient, db_session: Session) -> None:  # AC-63
    sid = create_shipment(client)
    (doc_id,) = _upload_n(client, sid, 1)
    (job,) = _jobs(client, status="queued")
    assert job["document_id"] == doc_id
    assert client.get(f"/api/v1/jobs/{job['id']}").json()["status"] == "queued"
    cancelled = client.post(f"/api/v1/jobs/{job['id']}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert client.get(f"/api/v1/documents/{doc_id}").json()["status"] == "uploaded"
    again = client.post(f"/api/v1/jobs/{job['id']}/cancel")
    assert_error_shape(again, 409, "job_not_queued")
    assert client.get(f"/api/v1/jobs/{job['id']}").json()["status"] == "cancelled"
    assert_error_shape(client.post(f"/api/v1/jobs/{'0' * 32}/cancel"), 404)
    assert db_session.query(AuditEvent).filter_by(event_type="job_cancelled").count() == 1
    assert_error_shape(client.get("/api/v1/jobs", params={"status": "bogus"}), 422)


def test_cancel_running_job_conflict(client: TestClient, settings: Settings) -> None:  # AC-63
    sid = create_shipment(client)
    _upload_n(client, sid, 1)
    engine = make_engine(settings.database_url)
    with make_session_factory(engine)() as session:
        claimed = queue.claim_next(session)
    engine.dispose()
    assert claimed is not None
    assert_error_shape(client.post(f"/api/v1/jobs/{claimed.job_id}/cancel"), 409)
    assert client.get(f"/api/v1/jobs/{claimed.job_id}").json()["status"] == "running"


# --- Worker ---


def test_unconfigured_model_pauses_with_model_unconfigured(
    client_factory: ClientFactory, make_settings: SettingsFactory, db_session: Session
) -> None:
    client = client_factory(make_settings(worker_enabled=True))
    sid = create_shipment(client)
    (doc_id,) = _upload_n(client, sid, 1)
    wait_for(lambda: _jobs(client)[0]["status"] == "paused")
    (job,) = _jobs(client)
    assert job["pause_reason"] == "model_unconfigured" and job["resume_at"] is None
    queue_view = client.get("/api/v1/queue").json()
    assert queue_view["worker"]["state"] == "running"
    assert queue_view["counts"]["paused"] == 1
    assert queue_view["paused"][0]["pause_reason"] == "model_unconfigured"
    doc = client.get(f"/api/v1/documents/{doc_id}").json()
    assert doc["status"] == "paused"  # never "processed" without a model (AC-18)
    assert db_session.query(ExtractedField).count() == 0


def test_worker_runs_one_job_at_a_time(
    client_factory: ClientFactory, make_settings: SettingsFactory
) -> None:  # AC-12
    settings = make_settings(worker_enabled=True)
    engine = make_engine(settings.database_url)
    factory = make_session_factory(engine)
    observed: list[int] = []
    lock = threading.Lock()

    def handler(ctx: JobContext) -> Outcome:
        with factory() as session, lock:
            observed.append(queue.count_running(session))
        return Succeeded()

    client = client_factory(settings, handler=handler)
    sid = create_shipment(client)
    _upload_n(client, sid, 5)
    wait_for(lambda: all(j["status"] == "succeeded" for j in _jobs(client)) and len(observed) == 5)
    assert max(observed) == 1
    engine.dispose()


def test_handler_error_fails_only_that_job(
    client_factory: ClientFactory, make_settings: SettingsFactory
) -> None:  # AC-13
    calls: list[str] = []

    def handler(ctx: JobContext) -> Outcome:
        calls.append(ctx.document_id)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return Succeeded()

    client = client_factory(make_settings(worker_enabled=True), handler=handler)
    sid = create_shipment(client)
    first, second = _upload_n(client, sid, 2)
    wait_for(lambda: {j["status"] for j in _jobs(client)} == {"failed", "succeeded"})
    by_doc = {j["document_id"]: j for j in _jobs(client)}
    assert by_doc[first]["error_code"] == "handler_error:RuntimeError"
    assert by_doc[second]["status"] == "succeeded"
    assert client.get(f"/api/v1/documents/{first}").json()["status"] == "failed"
    assert client.get("/api/v1/health").json()["worker"]["state"] == "running"


def test_paused_job_resumes_after_resume_time(
    client_factory: ClientFactory, make_settings: SettingsFactory, db_session: Session
) -> None:  # AC-17 mechanics (no model involved)
    attempts: list[int] = []

    def handler(ctx: JobContext) -> Outcome:
        attempts.append(ctx.attempt)
        if ctx.attempt == 1:
            return Paused("rate_limited", resume_at=utcnow() + timedelta(milliseconds=300))
        return Succeeded()

    client = client_factory(make_settings(worker_enabled=True), handler=handler)
    sid = create_shipment(client)
    _upload_n(client, sid, 1)
    wait_for(lambda: _jobs(client)[0]["status"] == "succeeded")
    assert attempts == [1, 2]
    db_session.expire_all()
    types = [e.event_type for e in db_session.query(AuditEvent).order_by(AuditEvent.created_at)]
    assert types.count("job_paused") == 1 and types.count("job_resumed") == 1


def test_failed_outcome_recorded(
    client_factory: ClientFactory, make_settings: SettingsFactory
) -> None:
    client = client_factory(
        make_settings(worker_enabled=True), handler=lambda ctx: Failed("unreadable_text")
    )
    sid = create_shipment(client)
    _upload_n(client, sid, 1)
    wait_for(lambda: _jobs(client)[0]["status"] == "failed")
    assert _jobs(client)[0]["error_code"] == "unreadable_text"


def test_restart_resets_running_jobs(
    client_factory: ClientFactory, make_settings: SettingsFactory, db_session: Session
) -> None:  # AC-10
    settings = make_settings()
    first = client_factory(settings)
    sid = create_shipment(first)
    _upload_n(first, sid, 1)
    engine = make_engine(settings.database_url)
    with make_session_factory(engine)() as session:
        claimed = queue.claim_next(session)  # simulate a crash mid-job
    engine.dispose()
    assert claimed is not None
    first.__exit__(None, None, None)

    second = client_factory(settings)  # new app instance: lifespan runs the reset
    job = second.get(f"/api/v1/jobs/{claimed.job_id}").json()
    assert job["status"] == JobStatus.queued.value
    db_session.expire_all()
    (event,) = db_session.query(AuditEvent).filter_by(event_type="job_reset_on_startup").all()
    assert event.job_id == claimed.job_id
