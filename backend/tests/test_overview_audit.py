"""Read-only Home endpoints: global audit feed (AC-86) and workspace overview (AC-87)."""

from __future__ import annotations

import io
import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from cargomind.db.models import AuditEvent, DocumentPage
from cargomind.logging_config import configure_logging
from tests.conftest import assert_error_shape, create_shipment

# `e2e` is a pytest fixture reused from the 3a end-to-end tests.
from tests.test_pipeline_e2e import (
    PARTIES,
    _upload_all,
    e2e,  # noqa: F401 - fixture, injected by pytest
    invoice_pages,
    packing_pages,
)

pytestmark = pytest.mark.api


def test_overview_is_zero_on_an_empty_database(client: TestClient) -> None:
    body = client.get("/api/v1/overview").json()
    assert body["shipments"] == {"total": 0, "by_status": {}}
    assert body["documents"] == {"total": 0, "by_status": {}}
    assert body["fields_needing_review"] == 0
    assert body["exceptions_open"] == {
        "total": 0,
        "by_severity": {"low": 0, "medium": 0, "high": 0, "critical": 0},
    }
    assert body["reconciliation"]["total"] == 0
    assert set(body["reconciliation"]["by_status"].values()) == {0}


def test_audit_feed_empty(client: TestClient) -> None:
    assert client.get("/api/v1/audit").json() == {
        "items": [],
        "total": 0,
        "limit": 50,
        "offset": 0,
    }
    assert_error_shape(client.get("/api/v1/audit?limit=0"), 422)
    assert_error_shape(client.get("/api/v1/audit?limit=201"), 422)


def test_audit_feed_is_global_newest_first_and_paginates(e2e: Any) -> None:
    client, _ = e2e()
    a = create_shipment(client, "First")
    b = create_shipment(client, "Second")
    _upload_all(client, a, [packing_pages()])
    feed = client.get("/api/v1/audit?limit=200").json()
    assert feed["total"] == len(feed["items"])
    assert {a, b} <= {e["shipment_id"] for e in feed["items"]}
    times = [e["created_at"] for e in feed["items"]]
    assert times == sorted(times, reverse=True)
    page = client.get("/api/v1/audit?limit=2&offset=1").json()
    assert [e["id"] for e in page["items"]] == [e["id"] for e in feed["items"][1:3]]
    per_shipment = client.get(f"/api/v1/shipments/{a}/audit?limit=200").json()
    assert {e["id"] for e in per_shipment["items"]} <= {e["id"] for e in feed["items"]}
    # Kept after deletion, like the per-shipment listing (AC-43)
    client.delete(f"/api/v1/shipments/{a}")
    after = client.get("/api/v1/audit?limit=200").json()
    assert after["total"] > feed["total"]
    assert after["items"][0]["event_type"] == "shipment_deleted"


def test_audit_feed_contains_no_page_text(e2e: Any, db_session: Session) -> None:
    marker = "FEEDCANARY4417"  # on the page, but in no extracted field
    buf = io.StringIO()
    handler = configure_logging("DEBUG", [], stream=buf)
    try:
        client, _ = e2e()
        sid = create_shipment(client)
        (pl,) = _upload_all(client, sid, [packing_pages(extra=[f"Remarks {marker}"])])
        stored = db_session.scalars(
            select(DocumentPage.text).where(DocumentPage.document_id == pl)
        ).one()
        assert marker in stored
        feed = client.get("/api/v1/audit?limit=200").text
    finally:
        logging.getLogger().removeHandler(handler)
    assert marker not in feed and marker not in buf.getvalue()
    assert db_session.query(AuditEvent).count() == client.get("/api/v1/audit").json()["total"]


# Ambiguous number and date formats make fields uncertain (AC-24), so "needs review" > 0.
AMBIGUOUS_INVOICE = [
    [
        "COMMERCIAL INVOICE",
        "Invoice No: INV-2",
        "Invoice Date: 03/04/2026",
        "Currency: EUR",
        *PARTIES,
        "Item: Bolts | 1 | 1.234 | 1.234",
        "Invoice Total: 1.234",
    ]
]


def _value_kinds(client: TestClient, doc_ids: list[str]) -> list[str]:
    # No reprocessing here, so the listing holds no proposal rows: every row is extracted.
    return [
        f["value_kind"]
        for doc in doc_ids
        for f in client.get(f"/api/v1/documents/{doc}/fields").json()
    ]


def test_overview_counts_agree_with_resource_endpoints(e2e: Any) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    docs = _upload_all(client, sid, [invoice_pages(), packing_pages(), AMBIGUOUS_INVOICE])
    create_shipment(client, "Empty")
    body = client.get("/api/v1/overview").json()

    shipments = client.get("/api/v1/shipments?limit=200").json()
    assert body["shipments"]["total"] == len(shipments) == 2
    assert sum(body["shipments"]["by_status"].values()) == 2
    assert body["documents"]["total"] == len(docs)

    uncertain = _value_kinds(client, list(docs)).count("uncertain")
    assert body["fields_needing_review"] == uncertain >= 3

    open_exc = [
        e
        for status in ("open", "in_review")
        for e in client.get(f"/api/v1/exceptions?status={status}&limit=200").json()
    ]
    assert body["exceptions_open"]["total"] == len(open_exc)
    for severity, n in body["exceptions_open"]["by_severity"].items():
        assert n == sum(1 for e in open_exc if e["severity"] == severity)

    recs = client.get(f"/api/v1/shipments/{sid}/reconciliation").json()
    assert body["reconciliation"]["total"] == len(recs)
    for status, n in body["reconciliation"]["by_status"].items():
        assert n == sum(1 for r in recs if r["status"] == status)


def test_overview_and_feed_are_read_only(client: TestClient) -> None:
    for path in ("/api/v1/audit", "/api/v1/overview"):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            assert client.request(method, path).status_code == 405
