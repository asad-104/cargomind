"""Read-only Shipments endpoints: summaries with counts (AC-89) and a shipment's queue
with wait estimates from the configured limits (AC-90)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from cargomind.db.enums import ExceptionSourceType, JobStatus, Severity
from cargomind.db.models import ProcessingJob, ShipmentException
from cargomind.db.session import make_engine, make_session_factory
from cargomind.services import audit
from cargomind.services.container import WorkerStatus
from cargomind.services.summaries import SYNTHETIC_EVENT, shipment_queue
from tests.conftest import create_shipment, upload
from tests.helpers.files import make_text_pdf

pytestmark = pytest.mark.api


def _pdf(pages: int, tag: str) -> bytes:
    return make_text_pdf([[f"PACKING LIST {tag} page {i + 1}"] for i in range(pages)])


@pytest.fixture
def client(client_factory: Any) -> TestClient:
    c: TestClient = client_factory()
    return c


def _session(client: TestClient) -> Any:
    settings = client.app.state.container.settings  # type: ignore[attr-defined]
    return make_session_factory(make_engine(settings.database_url))()


def test_summaries_count_documents_exceptions_and_activity(client: TestClient) -> None:
    a = create_shipment(client, "Rotterdam inbound")
    b = create_shipment(client, "Hamburg outbound")
    upload(client, a, _pdf(1, "a1"), "a1.pdf")
    upload(client, a, _pdf(2, "a2"), "a2.pdf")
    with _session(client) as s:
        s.add(
            ShipmentException(
                shipment_id=a,
                source_type=ExceptionSourceType.validation_result,
                source_id="k1",
                severity=Severity.high,
                title="t",
                explanation="e",
            )
        )
        s.commit()
    page = client.get("/api/v1/shipment-summaries").json()
    assert page["total"] == 2
    by_id = {i["id"]: i for i in page["items"]}
    assert by_id[a]["documents_total"] == 2
    assert by_id[a]["documents_by_status"] == {"queued": 2}  # worker disabled in tests
    assert by_id[a]["exceptions_open"] == 1 and by_id[b]["exceptions_open"] == 0
    assert by_id[a]["last_activity_at"] is not None
    assert by_id[a]["synthetic_example"] is False and by_id[a]["approved_by"] is None
    one = client.get(f"/api/v1/shipments/{a}/summary").json()
    assert one["documents_total"] == 2


def test_summaries_search_and_status_filter(client: TestClient) -> None:
    create_shipment(client, "Rotterdam inbound")
    create_shipment(client, "Hamburg outbound")
    found = client.get("/api/v1/shipment-summaries?q=ROTTER").json()
    assert [i["name"] for i in found["items"]] == ["Rotterdam inbound"]
    assert client.get("/api/v1/shipment-summaries?status=approved").json()["total"] == 0
    assert client.get("/api/v1/shipment-summaries?status=open").json()["total"] == 2
    assert client.get("/api/v1/shipment-summaries?status=bogus").status_code == 422


def test_synthetic_label_only_from_the_seed_event(client: TestClient) -> None:
    sid = create_shipment(client, "Seeded")
    assert client.get(f"/api/v1/shipments/{sid}/summary").json()["synthetic_example"] is False
    with _session(client) as s:
        audit.record(s, SYNTHETIC_EVENT, actor="seed-script", shipment_id=sid)
        s.commit()
    assert client.get(f"/api/v1/shipments/{sid}/summary").json()["synthetic_example"] is True


def test_summary_endpoints_are_read_only(client: TestClient) -> None:
    sid = create_shipment(client)
    assert client.post("/api/v1/shipment-summaries").status_code == 405
    assert client.post(f"/api/v1/shipments/{sid}/queue").status_code == 405


def test_queue_positions_follow_claim_order_and_name_the_block(client: TestClient) -> None:
    sid = create_shipment(client)
    first = upload(client, sid, _pdf(2, "q1"), "q1.pdf").json()["id"]
    second = upload(client, sid, _pdf(3, "q2"), "q2.pdf").json()["id"]
    out = client.get(f"/api/v1/shipments/{sid}/queue").json()
    docs = {d["document_id"]: d for d in out["documents"]}
    assert docs[first]["position"] == 1 and docs[second]["position"] == 2
    assert docs[first]["pages_ahead"] == 0 and docs[second]["pages_ahead"] == 2
    # No model key in tests: the queue cannot move, so no wait is estimated.
    assert out["blocked_reason"] == "model_unconfigured"
    assert all(d["estimated_wait_seconds"] is None for d in out["documents"])


def _configured(make_settings: Any) -> Any:
    return make_settings(
        ai_provider="gemini",
        gemini_api_key="test-key",
        gemini_primary_model="gemini-test",
        gemini_primary_verified_version="v",
        gemini_primary_listed_version="v",
        gemini_primary_rpm=15,
        model_rate_limit_rps=1.0,
    )


def test_wait_estimate_is_pages_times_the_limit_pace(
    client_factory: Any, make_settings: Any
) -> None:
    settings = _configured(make_settings)
    client = client_factory(settings)
    sid = create_shipment(client)
    first = upload(client, sid, _pdf(2, "e1"), "e1.pdf").json()["id"]
    second = upload(client, sid, _pdf(3, "e2"), "e2.pdf").json()["id"]
    with _session(client) as s:
        out = shipment_queue(s, settings, WorkerStatus("running"), sid)
    docs = {d["document_id"]: d for d in out["documents"]}
    assert out["model"]["seconds_per_request"] == 4.0  # 60 s / 15 RPM > 1 s floor
    assert docs[first]["estimated_wait_seconds"] == 8  # its own 2 pages
    assert docs[second]["estimated_wait_seconds"] == 20  # 2 ahead + its own 3
    assert out["blocked_reason"] is None


def test_wait_estimate_adds_a_timed_global_pause(client_factory: Any, make_settings: Any) -> None:
    settings = _configured(make_settings)
    client = client_factory(settings)
    sid = create_shipment(client)
    held = upload(client, sid, _pdf(1, "p1"), "p1.pdf").json()["id"]
    waiting = upload(client, sid, _pdf(1, "p2"), "p2.pdf").json()["id"]
    now = datetime(2026, 11, 19, 8, 0, tzinfo=UTC)
    with _session(client) as s:
        job = s.scalar(select(ProcessingJob).where(ProcessingJob.document_id == held))
        assert job is not None
        job.status = JobStatus.paused
        job.pause_reason = "daily_quota_exhausted"
        job.not_before = now + timedelta(minutes=10)
        s.commit()
        out = shipment_queue(s, settings, WorkerStatus("running"), sid, now=now)
    docs = {d["document_id"]: d for d in out["documents"]}
    assert docs[held]["pause_reason"] == "daily_quota_exhausted"
    assert docs[held]["estimated_wait_seconds"] is None  # paused: shown with its resume time
    assert docs[waiting]["estimated_wait_seconds"] == 600 + 4
    assert out["held_until"] is not None


def test_queue_estimate_none_when_worker_not_running(
    client_factory: Any, make_settings: Any
) -> None:
    settings = _configured(make_settings)
    client = client_factory(settings)
    sid = create_shipment(client)
    upload(client, sid, _pdf(1, "w1"), "w1.pdf")
    with _session(client) as s:
        out = shipment_queue(s, settings, WorkerStatus("disabled"), sid)
    assert out["blocked_reason"] == "worker_disabled"
    assert out["documents"][0]["estimated_wait_seconds"] is None
