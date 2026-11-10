"""Startup re-queue of paused jobs (queue.requeue_paused, main.lifespan).

- model_unconfigured: re-queued only when a model is usable at startup.
- budget_exhausted: re-queued only when this month's usage is below the budget.
- every other pause reason is left alone.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from cargomind.adapters.model.base import ChatResult
from cargomind.adapters.model.fake import FakeModelAdapter
from cargomind.db.enums import JobStatus, ModelCallStatus
from cargomind.db.models import AuditEvent, ModelCall, ProcessingJob
from tests.conftest import ClientFactory, SettingsFactory, create_shipment, upload
from tests.helpers.files import make_pdf

pytestmark = pytest.mark.api
REASONS = ["model_unconfigured", "budget_exhausted", "rate_limited", "provider_auth"]


def _fake() -> FakeModelAdapter:
    return FakeModelAdapter(lambda r: ChatResult("{}", 1, 1))


def _prepare(client_factory: ClientFactory, settings: object, db: Session) -> dict[str, str]:
    client = client_factory(settings)
    sid = create_shipment(client)
    jobs: dict[str, str] = {}
    for i, reason in enumerate(REASONS):
        doc_id = upload(client, sid, make_pdf(1, text=f"doc {i}")).json()["id"]
        job = db.query(ProcessingJob).filter_by(document_id=doc_id).one()
        db.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job.id)
            .values(status=JobStatus.paused, pause_reason=reason)
        )
        db.commit()  # release the SQLite write lock before the next upload
        jobs[reason] = job.id
    return jobs


def _statuses(db: Session, jobs: dict[str, str]) -> dict[str, str]:
    db.expire_all()
    return {
        reason: db.get(ProcessingJob, job_id).status.value  # type: ignore[union-attr]
        for reason, job_id in jobs.items()
    }


def test_nothing_requeued_without_a_model(
    client_factory: ClientFactory, make_settings: SettingsFactory, db_session: Session
) -> None:
    settings = make_settings()
    jobs = _prepare(client_factory, settings, db_session)
    client_factory(settings)  # restart, still no model
    assert set(_statuses(db_session, jobs).values()) == {"paused"}


def test_model_and_budget_room_requeue_only_those_two(
    client_factory: ClientFactory, make_settings: SettingsFactory, db_session: Session
) -> None:
    settings = make_settings()
    jobs = _prepare(client_factory, settings, db_session)
    client_factory(settings, model_adapter=_fake())  # restart with a usable model
    assert _statuses(db_session, jobs) == {
        "model_unconfigured": "queued",
        "budget_exhausted": "queued",
        "rate_limited": "paused",
        "provider_auth": "paused",
    }
    events = db_session.query(AuditEvent).filter_by(event_type="job_resumed").all()
    assert {e.details["cleared"] for e in events} == {"model_unconfigured", "budget_exhausted"}


def test_budget_still_exhausted_stays_paused(
    client_factory: ClientFactory, make_settings: SettingsFactory, db_session: Session
) -> None:
    settings = make_settings(model_monthly_token_budget=1000)
    jobs = _prepare(client_factory, settings, db_session)
    db_session.add(
        ModelCall(
            provider="fake",
            model="m",
            model_version="v",
            prompt_version="p",
            input_tokens=1000,
            output_tokens=0,
            latency_ms=1,
            status=ModelCallStatus.succeeded,
            created_at=datetime.now(UTC),
        )
    )
    db_session.commit()
    client_factory(settings, model_adapter=_fake())
    statuses = _statuses(db_session, jobs)
    assert statuses["model_unconfigured"] == "queued"
    assert statuses["budget_exhausted"] == "paused"
    assert statuses["rate_limited"] == "paused" and statuses["provider_auth"] == "paused"
