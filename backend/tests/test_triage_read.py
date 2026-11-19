"""Read-only review-triage endpoints (AC-94 to AC-96): the reconciliation matrix, exception
rows and detail, and the approval state, which must agree with the approve endpoint."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from cargomind.db.enums import DocumentStatus, ReconciliationStatus
from cargomind.db.models import Document, ReconciliationResult
from tests.conftest import create_shipment
from tests.test_pipeline_e2e import e2e  # noqa: F401 - fixture
from tests.test_review_export import (
    R,
    bundle,
    close_all,
    exceptions,
    fields,
    move,
    reprocess,
)

pytestmark = pytest.mark.api


def _get(client: TestClient, path: str) -> Any:
    response = client.get(f"/api/v1{path}")
    assert response.status_code == 200, response.text
    return response.json()


def _approve(client: TestClient, sid: str) -> Any:
    return client.post(f"/api/v1/shipments/{sid}/approve", json={"reviewer": R})


# --- Reconciliation matrix (AC-94) ---


def test_matrix_rows_cells_and_pairs(e2e: Any) -> None:  # noqa: F811
    client, _, sid, (inv, pl, bl) = bundle(e2e)
    matrix = _get(client, f"/shipments/{sid}/reconciliation-matrix")
    assert [d["id"] for d in matrix["documents"]] == [inv, pl, bl]
    rows = {r["canonical_field"]: r for r in matrix["rows"]}
    gross = rows["gross_weight"]
    assert gross["status"] == "mismatch"  # 600 kg on the packing list vs 520 kg elsewhere
    assert gross["pairs"][0]["status"] == "mismatch"  # worst pair first
    assert sum(gross["counts"].values()) == len(gross["pairs"])
    cell = gross["cells"][pl]
    assert cell["state"] == "value"
    assert cell["evidence"]["document_name"] == "d1.pdf"
    assert cell["evidence"]["value"] == "600.0 kg"
    assert cell["evidence"]["source_excerpt"]
    # Explanations name documents by filename, never by internal ID.
    for row in matrix["rows"]:
        for pair in row["pairs"]:
            assert inv not in pair["explanation"] and pl not in pair["explanation"]
    # Rows follow the reading order: references before weights.
    names = [r["canonical_field"] for r in matrix["rows"]]
    assert names.index("po_number") < names.index("gross_weight")


def test_matrix_names_a_failed_page_as_the_reason(e2e: Any, db_session: Session) -> None:  # noqa: F811
    client, _, sid, (inv, pl, _) = bundle(e2e)
    # Shape a pair the way reconciliation stores a failed page (see results.save_reconciliation).
    a, b = sorted([inv, pl])
    db_session.execute(
        update(ReconciliationResult)
        .where(
            ReconciliationResult.canonical_field == "po_number",
            ReconciliationResult.document_a_id == a,
            ReconciliationResult.document_b_id == b,
        )
        .values(
            field_b_id=None,
            value_b=None,
            status=ReconciliationStatus.not_comparable,
            explanation=(
                f"po_number cannot be compared: extraction failed on page 1 of document {b}"
            ),
        )
    )
    db_session.commit()
    matrix = _get(client, f"/shipments/{sid}/reconciliation-matrix")
    row = next(r for r in matrix["rows"] if r["canonical_field"] == "po_number")
    pair = next(p for p in row["pairs"] if p["status"] == "not_comparable")
    name = "d0.pdf" if b == inv else "d1.pdf"
    assert pair["explanation"].endswith(f"page 1 of document {name}")
    # The other pairs still carry b's value; a failed-page cell appears only without one.
    assert row["cells"][b]["state"] in {"value", "not_comparable"}


def test_matrix_of_an_empty_shipment_is_empty(e2e: Any) -> None:  # noqa: F811
    client, _ = e2e()
    sid = create_shipment(client)
    assert _get(client, f"/shipments/{sid}/reconciliation-matrix") == {
        "shipment_id": sid,
        "documents": [],
        "rows": [],
    }
    assert client.get("/api/v1/shipments/nope/reconciliation-matrix").status_code == 404


# --- Exception rows and detail (AC-95) ---


def test_exception_rows_context_filters_and_order(e2e: Any) -> None:  # noqa: F811
    client, _, sid, (_, pl, _) = bundle(e2e)
    page = _get(client, f"/exception-rows?shipment_id={sid}")
    assert page["total"] == len(exceptions(client, sid)) > 0
    rec = next(r for r in page["items"] if r["fields"] == ["gross_weight"])
    assert rec["kind"] == "reconciliation"
    assert pl in [d["id"] for d in rec["documents"]] and len(rec["documents"]) == 2
    assert rec["shipment_name"] == "Test shipment"
    severities = [r["severity"] for r in page["items"]]
    rank = ["critical", "high", "medium", "low"]
    assert severities == sorted(severities, key=rank.index)  # all open: worst first
    assert page["counts"]["status"]["open"] == page["total"]

    only_high = _get(client, f"/exception-rows?shipment_id={sid}&severity=high")
    assert all(r["severity"] == "high" for r in only_high["items"])
    assert only_high["counts"] == page["counts"]  # counts ignore the filters
    found = _get(client, f"/exception-rows?shipment_id={sid}&q=GROSS_weight")
    assert found["total"] >= 1 and all("gross_weight" in r["fields"] for r in found["items"])
    assert _get(client, f"/exception-rows?shipment_id={sid}&q=zzz-nothing")["total"] == 0

    order = [r["id"] for r in page["items"]]
    move(client, rec["id"], "in_review")
    # Starting a review does not move the row (keyboard triage keeps its place).
    assert [r["id"] for r in _get(client, f"/exception-rows?shipment_id={sid}")["items"]] == order
    in_review = _get(client, f"/exception-rows?shipment_id={sid}&status=in_review")
    assert [r["id"] for r in in_review["items"]] == [rec["id"]]
    both = _get(client, f"/exception-rows?shipment_id={sid}&status=open&status=in_review")
    assert both["total"] == page["total"]
    # Global scope includes this shipment's rows.
    assert _get(client, "/exception-rows")["total"] >= page["total"]
    assert client.get("/api/v1/exception-rows?status=bogus").status_code == 422


def test_exception_detail_source_and_lifecycle(e2e: Any) -> None:  # noqa: F811
    client, _, sid, _ = bundle(e2e)
    rows = _get(client, f"/exception-rows?shipment_id={sid}")["items"]
    rec = next(r for r in rows if r["fields"] == ["gross_weight"])
    detail = _get(client, f"/exceptions/{rec['id']}/detail")
    src = detail["source"]
    assert src["kind"] == "reconciliation" and src["status"] == "mismatch"
    assert {src["a"]["document_id"], src["b"]["document_id"]} == {d["id"] for d in rec["documents"]}
    assert [h["event"] for h in detail["history"]] == ["created"]

    move(client, rec["id"], "in_review")
    move(client, rec["id"], "dismissed", reason="Known weighbridge variance")
    move(client, rec["id"], "open", note="Recheck with the carrier")
    history = _get(client, f"/exceptions/{rec['id']}/detail")["history"]
    assert [(h["from_status"], h["to_status"]) for h in history[1:]] == [
        ("open", "in_review"),
        ("in_review", "dismissed"),
        ("dismissed", "open"),
    ]
    assert history[2]["note"] == "Known weighbridge variance" and history[2]["actor"] == R

    validation = next((r for r in rows if r["kind"] == "validation"), None)
    if validation is not None:
        vsrc = _get(client, f"/exceptions/{validation['id']}/detail")["source"]
        assert vsrc["rule_id"] == validation["rule_id"] and vsrc["fields"]
    assert client.get("/api/v1/exceptions/nope/detail").status_code == 404


def test_detail_shows_a_changed_source_as_it_is_now(e2e: Any) -> None:  # noqa: F811
    client, _, sid, (_, pl, _) = bundle(e2e)
    rows = _get(client, f"/exception-rows?shipment_id={sid}")["items"]
    rec = next(r for r in rows if r["fields"] == ["gross_weight"])
    gross = fields(client, pl)["gross_weight"]
    response = client.post(
        f"/api/v1/fields/{gross['id']}/review",
        json={"reviewer": R, "action": "correct", "value": "520.0 kg"},
    )
    assert response.status_code == 200, response.text
    assert reprocess(client, pl)["status"] == "succeeded"
    detail = _get(client, f"/exceptions/{rec['id']}/detail")
    assert detail["source_changed"] is True and detail["status"] == "open"
    assert detail["source"]["status"] == "match"
    assert "source_changed" in [h["event"] for h in detail["history"]]


# --- Approval state (AC-96) agrees with POST /approve ---


def test_approval_state_matches_the_approve_endpoint(
    e2e: Any,  # noqa: F811
    db_session: Session,
) -> None:
    client, _, sid, (_, pl, _) = bundle(e2e)
    state = _get(client, f"/shipments/{sid}/approval")
    assert state["ready"] is False and state["api_code"] == "open_exceptions"
    blocked = _approve(client, sid)
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == state["api_code"]
    assert {b["code"] for b in state["blockers"]} == {"open_exceptions"}
    assert len(state["blockers"][0]["items"]) == len(exceptions(client, sid))

    close_all(client, sid)
    db_session.execute(
        update(Document)
        .where(Document.id == pl)
        .values(status=DocumentStatus.failed, failure_reason="text_extraction_failed")
    )
    db_session.commit()
    state = _get(client, f"/shipments/{sid}/approval")
    assert state["api_code"] == "documents_not_ready"
    assert state["blockers"][0]["items"][0]["id"] == pl
    assert _approve(client, sid).json()["error"]["code"] == "documents_not_ready"

    db_session.execute(
        update(Document)
        .where(Document.id == pl)
        .values(status=DocumentStatus.processed, failure_reason=None)
    )
    db_session.commit()
    state = _get(client, f"/shipments/{sid}/approval")
    assert state["ready"] is True and state["blockers"] == [] and state["api_code"] is None
    assert _approve(client, sid).status_code == 200
    state = _get(client, f"/shipments/{sid}/approval")
    assert state["approved"] is True and state["last_approval"]["reviewer"] == R
    assert state["approval_removed"] is None

    # Finalizing a document again removes the approval (AC-41); the state says when and why.
    assert reprocess(client, pl)["status"] == "succeeded"
    state = _get(client, f"/shipments/{sid}/approval")
    assert state["approved"] is False
    assert state["approval_removed"]["document_name"] == "d1.pdf"
    assert state["ready"] is (state["api_code"] is None)


def test_approval_state_lists_source_changed_separately(e2e: Any) -> None:  # noqa: F811
    client, _, sid, (_, pl, _) = bundle(e2e)
    gross = fields(client, pl)["gross_weight"]
    client.post(
        f"/api/v1/fields/{gross['id']}/review",
        json={"reviewer": R, "action": "correct", "value": "520.0 kg"},
    )
    assert reprocess(client, pl)["status"] == "succeeded"
    state = _get(client, f"/shipments/{sid}/approval")
    changed = next(b for b in state["blockers"] if b["code"] == "source_changed")
    assert changed["items"] and all(i["kind"] == "exception" for i in changed["items"])
    assert state["api_code"] == "open_exceptions"  # the API counts them as open


def test_approval_state_without_documents(e2e: Any) -> None:  # noqa: F811
    client, _ = e2e()
    sid = create_shipment(client)
    state = _get(client, f"/shipments/{sid}/approval")
    assert state["api_code"] == "no_documents"
    assert _approve(client, sid).json()["error"]["code"] == "no_documents"
