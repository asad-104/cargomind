"""Database constraints, migration parity, and queue semantics (AC-09, AC-10, AC-11, AC-43)."""

from __future__ import annotations

import threading
from datetime import timedelta
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.exc import DatabaseError, IntegrityError
from sqlalchemy.orm import Session

from cargomind.config import Settings
from cargomind.db.enums import (
    DetectedFileType,
    DocumentStatus,
    ExceptionSourceType,
    ExceptionStatus,
    FieldKind,
    JobStatus,
    ReviewStatus,
    Severity,
)
from cargomind.db.models import (
    AuditEvent,
    Document,
    ExtractedField,
    ProcessingJob,
    Shipment,
    ShipmentException,
)
from cargomind.db.session import make_engine, make_session_factory
from cargomind.db.types import new_id, utcnow
from cargomind.services import queue
from tests.conftest import alembic_config

pytestmark = pytest.mark.unit


def _shipment_with_docs(session: Session, n: int) -> tuple[str, list[str]]:
    shipment = Shipment(name="s")
    session.add(shipment)
    session.flush()
    doc_ids = []
    for _ in range(n):
        doc = Document(
            shipment_id=shipment.id,
            original_filename="f.pdf",
            stored_name=f"{new_id()}.pdf",
            detected_type=DetectedFileType.pdf,
            size_bytes=1,
            sha256=new_id() + new_id(),
            status=DocumentStatus.queued,
        )
        session.add(doc)
        session.flush()
        doc_ids.append(doc.id)
    session.commit()
    return shipment.id, doc_ids


def _enqueue_all(session: Session, shipment_id: str, doc_ids: list[str]) -> list[str]:
    job_ids = [queue.enqueue(session, d, shipment_id).id for d in doc_ids]
    session.commit()
    return job_ids


def test_sqlite_pragmas_on_every_connection(db_session: Session) -> None:
    assert db_session.execute(text("PRAGMA journal_mode")).scalar() == "wal"
    assert db_session.execute(text("PRAGMA foreign_keys")).scalar() == 1
    assert db_session.execute(text("PRAGMA busy_timeout")).scalar() == 5000


def test_models_match_migration(tmp_path: Path) -> None:
    db = tmp_path / "check.db"
    cfg = alembic_config(db)
    command.upgrade(cfg, "head")
    command.check(cfg)  # raises if autogenerate would produce changes


def test_audit_events_have_no_foreign_keys(db_session: Session) -> None:  # AC-43
    assert inspect(db_session.get_bind()).get_foreign_keys("audit_events") == []


def test_audit_events_are_append_only(db_session: Session) -> None:  # AC-43
    db_session.add(AuditEvent(event_type="t", actor="system"))
    db_session.commit()
    with pytest.raises(DatabaseError, match="append-only"):
        db_session.execute(text("UPDATE audit_events SET actor = 'x'"))
    db_session.rollback()
    with pytest.raises(DatabaseError, match="append-only"):
        db_session.execute(text("DELETE FROM audit_events"))
    db_session.rollback()


def test_reviewed_field_values_protected_by_trigger(db_session: Session) -> None:
    _, (doc_id,) = _shipment_with_docs(db_session, 1)
    field = ExtractedField(
        document_id=doc_id,
        page_number=1,
        field_path="invoice_total",
        kind=FieldKind.extracted,
        raw_value="10.00",
        review_status=ReviewStatus.confirmed,
        reviewed_by="Reviewer A",
        provider="test",
        model="test",
        model_version="test",
        prompt_version="t",
        pipeline_version="t",
    )
    db_session.add(field)
    db_session.commit()
    with pytest.raises(DatabaseError, match="protected"):
        db_session.execute(text("UPDATE extracted_fields SET raw_value = '99.00'"))
    db_session.rollback()


def test_exception_source_unique_and_dismissal_needs_reason(db_session: Session) -> None:
    shipment_id, _ = _shipment_with_docs(db_session, 0)

    def exc(**kw: object) -> ShipmentException:
        values: dict[str, object] = {
            "shipment_id": shipment_id,
            "source_type": ExceptionSourceType.validation_result,
            "source_id": "v1",
            "severity": Severity.high,
            "title": "t",
            "explanation": "e",
        }
        values.update(kw)
        return ShipmentException(**values)

    db_session.add(exc())
    db_session.commit()
    db_session.add(exc())
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
    db_session.add(
        exc(source_id="v2", status=ExceptionStatus.dismissed, reviewer="R", dismiss_reason="  ")
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_one_active_job_per_document(db_session: Session) -> None:  # AC-11 (enqueue idempotency)
    shipment_id, (doc_id,) = _shipment_with_docs(db_session, 1)
    _enqueue_all(db_session, shipment_id, [doc_id])
    db_session.add(ProcessingJob(document_id=doc_id, pipeline_version="x"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_claim_is_atomic_across_two_claimers(settings: Settings) -> None:  # AC-09
    engine = make_engine(settings.database_url)
    factory = make_session_factory(engine)
    with factory() as session:
        shipment_id, doc_ids = _shipment_with_docs(session, 40)
        job_ids = set(_enqueue_all(session, shipment_id, doc_ids))

    claimed: dict[str, list[str]] = {"a": [], "b": []}
    barrier = threading.Barrier(2)

    def claimer(name: str) -> None:
        barrier.wait()
        with factory() as session:
            while (job := queue.claim_next(session)) is not None:
                claimed[name].append(job.job_id)

    threads = [threading.Thread(target=claimer, args=(n,)) for n in ("a", "b")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    all_claims = claimed["a"] + claimed["b"]
    assert len(all_claims) == len(set(all_claims)) == len(job_ids)
    assert set(all_claims) == job_ids
    with factory() as session:
        assert queue.count_running(session) == len(job_ids)
    engine.dispose()


def test_reset_stale_running_on_startup(db_session: Session) -> None:  # AC-10
    shipment_id, doc_ids = _shipment_with_docs(db_session, 2)
    _enqueue_all(db_session, shipment_id, doc_ids)
    claimed = queue.claim_next(db_session)
    assert claimed is not None
    reset = queue.reset_stale_running(db_session)
    assert reset == [claimed.job_id]
    job = db_session.get(ProcessingJob, claimed.job_id)
    assert job is not None and job.status == JobStatus.queued
    events = db_session.query(AuditEvent).filter_by(event_type="job_reset_on_startup").all()
    assert [e.job_id for e in events] == [claimed.job_id]


def test_paused_job_resumes_only_when_due(db_session: Session) -> None:  # AC-17 mechanics
    shipment_id, (doc_id,) = _shipment_with_docs(db_session, 1)
    _enqueue_all(db_session, shipment_id, [doc_id])
    claimed = queue.claim_next(db_session)
    assert claimed is not None
    resume_at = utcnow() + timedelta(seconds=30)
    assert queue.mark_paused(db_session, claimed.job_id, doc_id, "rate_limited", resume_at)
    assert queue.resume_due(db_session, now=utcnow()) == []
    assert queue.resume_due(db_session, now=resume_at + timedelta(seconds=1)) == [claimed.job_id]
    doc = db_session.get(Document, doc_id)
    db_session.refresh(doc)
    assert doc is not None and doc.status == DocumentStatus.queued


def test_finish_only_applies_to_running_jobs(db_session: Session) -> None:
    shipment_id, (doc_id,) = _shipment_with_docs(db_session, 1)
    (job_id,) = _enqueue_all(db_session, shipment_id, [doc_id])
    assert queue.mark_succeeded(db_session, job_id, doc_id) is False
