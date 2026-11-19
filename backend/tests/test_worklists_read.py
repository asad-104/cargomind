"""Read-only work lists across shipments (AC-97 to AC-99): the activity timeline with
filters, documents across shipments, and the review queue."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from cargomind.db.enums import ReconciliationStatus
from cargomind.db.models import ExtractedField, ReconciliationResult, ShipmentException
from tests.conftest import create_shipment
from tests.helpers.fake_model import HonestFake
from tests.test_pipeline_e2e import _upload_all, e2e, invoice_pages  # noqa: F401 - fixture
from tests.test_review_export import R, bundle, fields, reprocess

pytestmark = pytest.mark.api


def _get(client: TestClient, path: str) -> Any:
    response = client.get(f"/api/v1{path}")
    assert response.status_code == 200, response.text
    return response.json()


def _correct_gross(client: TestClient, pl: str) -> str:
    gross = fields(client, pl)["gross_weight"]
    response = client.post(
        f"/api/v1/fields/{gross['id']}/review",
        json={"reviewer": R, "action": "correct", "value": "520.0 kg"},
    )
    assert response.status_code == 200, response.text
    return str(gross["id"])


# --- Activity (AC-97) ---


def test_activity_filters_by_type_and_actor_with_facets(e2e: Any) -> None:  # noqa: F811
    client, _, sid, (_, pl, _) = bundle(e2e)
    _correct_gross(client, pl)
    page = _get(client, f"/activity?shipment_id={sid}")
    assert page["total"] == sum(page["event_types"].values()) == sum(page["actors"].values())
    assert page["event_types"]["upload_accepted"] == 3
    assert page["actors"][R] >= 1
    times = [i["created_at"] for i in page["items"]]
    assert times == sorted(times, reverse=True)  # newest first
    uploads = [i for i in page["items"] if i["event_type"] == "upload_accepted"]
    assert {i["shipment_name"] for i in uploads} == {"Test shipment"}
    assert {i["document_name"] for i in uploads} == {"d0.pdf", "d1.pdf", "d2.pdf"}

    by_actor = _get(client, f"/activity?shipment_id={sid}&actor={R}")
    assert by_actor["items"] and {i["actor"] for i in by_actor["items"]} == {R}
    assert by_actor["actors"] == page["actors"]  # facets ignore the filter
    reviewed = _get(client, "/activity?event_type=field_reviewed&event_type=upload_accepted")
    assert {i["event_type"] for i in reviewed["items"]} == {"field_reviewed", "upload_accepted"}

    # Another shipment's events are outside this shipment's scope, but in the global view.
    other = create_shipment(client, "Other")
    assert _get(client, f"/activity?shipment_id={sid}")["total"] == page["total"]
    assert any(i["shipment_id"] == other for i in _get(client, "/activity")["items"])


def test_activity_never_carries_document_text(e2e: Any) -> None:  # noqa: F811
    client, _, sid, _ = bundle(e2e)
    text = json.dumps(_get(client, f"/activity?shipment_id={sid}"))
    for line in invoice_pages()[0]:
        if len(line) > 12:  # labels and values printed on the page
            assert line not in text, line


# --- Documents across shipments (AC-98) ---


def test_document_rows_filters_counts_and_failed_pages(e2e: Any) -> None:  # noqa: F811
    client, _, _, (_, pl, _) = bundle(e2e)
    rows = _get(client, "/document-rows")
    assert rows["total"] == 3 and rows["by_status"] == {"processed": 3}
    assert sum(rows["by_type"].values()) == 3
    row = {r["id"]: r for r in rows["items"]}[pl]
    assert row["shipment_name"] == "Test shipment" and row["doc_type"] == "packing_list"
    assert row["page_count"] >= 1 and row["pages_failed"] == 0
    only = _get(client, "/document-rows?doc_type=packing_list")
    assert [r["id"] for r in only["items"]] == [pl]
    assert only["by_type"] == rows["by_type"]  # counts before the type filter
    assert _get(client, "/document-rows?q=d2")["total"] == 1
    assert _get(client, "/document-rows?status=failed")["total"] == 0
    assert client.get("/api/v1/document-rows?status=bogus").status_code == 422


def test_document_rows_count_failed_pages(e2e: Any) -> None:  # noqa: F811
    client, _ = e2e(HonestFake(content=lambda r, n: '{"gross_weight": "520 kg"}'))
    sid = create_shipment(client)
    (ci,) = _upload_all(client, sid, [invoice_pages()])
    row = _get(client, "/document-rows")["items"][0]
    assert row["id"] == ci and row["pages_failed"] == 2


# --- Review queue (AC-99) ---


def test_review_queue_lists_every_kind_most_urgent_first(
    e2e: Any,  # noqa: F811
    db_session: Session,
) -> None:
    client, _, sid, (_, pl, _) = bundle(e2e)
    human = _correct_gross(client, pl)
    reprocess(client, pl)  # the AI still reads 600 kg: a proposal next to the human value
    # Shape one comparison the way reconciliation stores an uncertain value.
    rec = db_session.scalars(
        select(ReconciliationResult).where(
            ReconciliationResult.shipment_id == sid,
            ReconciliationResult.canonical_field == "package_count",
        )
    ).first()
    assert rec is not None
    db_session.execute(
        update(ExtractedField).where(ExtractedField.id == rec.field_b_id).values(uncertain=True)
    )
    db_session.execute(
        update(ReconciliationResult)
        .where(ReconciliationResult.id == rec.id)
        .values(status=ReconciliationStatus.needs_review)
    )
    db_session.add(
        ShipmentException(
            shipment_id=sid,
            document_id=None,
            source_type="reconciliation_result",
            # The natural key, as exception generation writes it (ADR 0025).
            source_id=f"{rec.document_a_id}:{rec.document_b_id}:{rec.canonical_field}",
            severity="low",
            status="open",
            title="Needs review: package_count",
            explanation="cannot compare reliably",
        )
    )
    db_session.commit()

    queue = _get(client, "/review-queue")
    kinds = [i["kind"] for i in queue["items"]]
    order = ["failed_page", "proposal", "needs_review", "uncertain_field"]
    assert kinds == sorted(kinds, key=order.index)
    assert queue["counts"]["proposal"] == 1 and queue["counts"]["needs_review"] == 1
    assert queue["counts"]["uncertain_field"] >= 1
    assert queue["counts_total"] == queue["total"] == len(queue["items"])
    proposal = next(i for i in queue["items"] if i["kind"] == "proposal")
    assert proposal["field_id"] == human and proposal["field_path"] == "gross_weight"
    assert proposal["document_id"] == pl and proposal["shipment_name"] == "Test shipment"
    review = next(i for i in queue["items"] if i["kind"] == "needs_review")
    assert review["field_id"] == rec.field_b_id  # opens the uncertain side
    only = _get(client, "/review-queue?kind=proposal")
    assert [i["kind"] for i in only["items"]] == ["proposal"]
    assert only["counts"] == queue["counts"]  # counts before the kind filter
    assert _get(client, f"/review-queue?shipment_id={sid}")["total"] == queue["total"]


def test_review_queue_failed_pages_and_empty(e2e: Any) -> None:  # noqa: F811
    client, _ = e2e(HonestFake(content=lambda r, n: '{"gross_weight": "520 kg"}'))
    assert _get(client, "/review-queue")["counts_total"] == 0
    sid = create_shipment(client)
    (ci,) = _upload_all(client, sid, [invoice_pages()])
    queue = _get(client, "/review-queue")
    failed = [i for i in queue["items"] if i["kind"] == "failed_page"]
    assert [(i["document_id"], i["page"]) for i in failed] == [(ci, 1), (ci, 2)]
    assert all("budget exhausted" in (i["reason"] or "") for i in failed)
    assert client.get("/api/v1/review-queue?shipment_id=missing").status_code == 404


def test_review_queue_needs_review_comes_from_the_pipeline(e2e: Any) -> None:  # noqa: F811
    """A packing-list gross weight whose excerpt is not on its page is uncertain;
    reconciliation stores Needs review and exception generation writes its natural key. The
    queue must find it from that key."""
    from tests.test_pipeline_e2e import lading_pages, packing_pages

    def unverifiable(answer: dict[str, Any], text: str) -> dict[str, Any]:
        if "PACKING LIST" in text and "gross_weight" in answer:
            answer["gross_weight"] = {"value": "520.0 kg", "excerpt": "Gross 520.0 kg (elsewhere)"}
        return answer

    client, _ = e2e(HonestFake(override=unverifiable))
    sid = create_shipment(client)
    _, pl, _ = _upload_all(client, sid, [invoice_pages(), packing_pages(), lading_pages()])
    queue = _get(client, f"/review-queue?shipment_id={sid}&kind=needs_review")
    assert queue["counts"]["needs_review"] >= 1, queue["counts"]
    item = queue["items"][0]
    assert item["field_path"] == "gross_weight"
    assert item["document_id"] == pl  # the uncertain side
    gross = fields(client, pl)["gross_weight"]
    assert item["field_id"] == gross["id"] and gross["uncertain"] is True


def test_activity_orders_same_time_events_by_writing_order(
    e2e: Any,  # noqa: F811
    db_session: Session,
) -> None:
    """Events written in one transaction can share a timestamp; they list newest-written
    first, never in the order of their random IDs."""
    from datetime import UTC, datetime

    from cargomind.services import audit

    client, _ = e2e()
    sid = create_shipment(client)
    at = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
    for n in range(6):
        event = audit.record(db_session, f"tie_{n}", shipment_id=sid)
        event.created_at = at
    db_session.commit()
    items = _get(client, f"/activity?shipment_id={sid}")["items"]
    ties = [i["event_type"] for i in items if i["event_type"].startswith("tie_")]
    assert ties == [f"tie_{n}" for n in reversed(range(6))]
