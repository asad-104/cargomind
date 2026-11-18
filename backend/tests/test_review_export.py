"""Phase 3b: field review, exception lifecycle, approval, reprocess, document delete,
audit listing, export, document pages, source changes and value kinds.

AC-11, AC-37, AC-39 to AC-42, AC-45 to AC-47, AC-71 to AC-74.
"""

from __future__ import annotations

import csv
import io
import io as _io
import json
import logging
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from cargomind.db.enums import DocumentStatus, ExceptionStatus, ReviewStatus
from cargomind.db.models import (
    AuditEvent,
    Document,
    DocumentPage,
    ExtractedField,
    ReviewAction,
    ShipmentException,
)
from cargomind.logging_config import configure_logging
from cargomind.services.export import CSV_COLUMNS, ShipmentExport, csv_cell, schema_text
from cargomind.services.fields import value_kind
from tests.conftest import assert_error_shape, create_shipment, upload, wait_for
from tests.helpers.fake_model import FakeOcr, HonestFake
from tests.helpers.files import make_png, malformed_pdf

# `e2e` is a pytest fixture reused from the 3a end-to-end tests.
from tests.test_pipeline_e2e import (
    _upload_all,
    e2e,  # noqa: F401 - fixture, injected by pytest
    invoice_pages,
    lading_pages,
    packing_pages,
)

pytestmark = pytest.mark.api
REPO = Path(__file__).resolve().parents[2]
R = "Reviewer A"


# --- helpers ---


def exceptions(client: TestClient, sid: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/shipments/{sid}/exceptions")
    assert response.status_code == 200, response.text
    return list(response.json())


def fields(client: TestClient, doc_id: str) -> dict[str, dict[str, Any]]:
    response = client.get(f"/api/v1/documents/{doc_id}/fields")
    assert response.status_code == 200, response.text
    out: dict[str, dict[str, Any]] = {}
    for f in response.json():
        if f["field_path"] not in out or (
            out[f["field_path"]]["raw_value"] is None and f["raw_value"] is not None
        ):
            out[f["field_path"]] = f
    return out


def move(client: TestClient, exc_id: str, status: str, **extra: Any) -> Any:
    return client.post(
        f"/api/v1/exceptions/{exc_id}/review", json={"reviewer": R, "status": status, **extra}
    )


def close_all(client: TestClient, sid: str) -> None:
    for exc in exceptions(client, sid):
        if exc["status"] == "open":
            assert move(client, exc["id"], "in_review").status_code == 200
        if exc["status"] in {"open", "in_review"}:
            assert move(client, exc["id"], "resolved", note="checked").status_code == 200


def reprocess(client: TestClient, doc_id: str, **body: Any) -> dict[str, Any]:
    response = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"reviewer": R, **body})
    assert response.status_code == 202, response.text
    job = response.json()
    wait_for(
        lambda: (
            client.get(f"/api/v1/jobs/{job['id']}").json()["status"]
            in {"succeeded", "failed", "paused"}
        ),
        timeout=30,
    )
    return dict(client.get(f"/api/v1/jobs/{job['id']}").json())


def bundle(e2e: Any, **overrides: Any) -> tuple[TestClient, Any, str, list[str]]:
    client, fake = e2e(**overrides)
    sid = create_shipment(client)
    ids = _upload_all(
        client, sid, [invoice_pages(), packing_pages(gross="600.0 kg"), lading_pages()]
    )
    return client, fake, sid, ids


# --- Field review (AC-39, AC-40) ---


def test_correct_and_confirm_field(e2e: Any, db_session: Session) -> None:
    client, _, _, (_, pl, _) = bundle(e2e)
    gross = fields(client, pl)["gross_weight"]
    response = client.post(
        f"/api/v1/fields/{gross['id']}/review",
        json={
            "reviewer": R,
            "action": "correct",
            "value": "520.0 kg",
            "note": "per weighbridge ticket",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["raw_value"] == "600.0 kg" and body["normalized_value"] == "600"  # AI kept
    assert body["human_value"] == "520.0 kg" and body["value"] == "520.0 kg"
    assert body["review_status"] == "corrected" and body["reviewed_by"] == R
    assert body["value_kind"] == "human_confirmed"
    action = db_session.scalars(
        select(ReviewAction).where(ReviewAction.target_id == gross["id"])
    ).one()
    assert (action.before_value, action.after_value, action.note) == (
        "600.0 kg",
        "520.0 kg",
        "per weighbridge ticket",
    )
    net = fields(client, pl)["net_weight"]
    confirmed = client.post(
        f"/api/v1/fields/{net['id']}/review", json={"reviewer": R, "action": "confirm"}
    ).json()
    assert confirmed["review_status"] == "confirmed" and confirmed["human_value"] is None
    events = db_session.query(AuditEvent).filter_by(event_type="field_reviewed").all()
    assert len(events) == 2 and all("520.0 kg" not in json.dumps(e.details) for e in events)


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"reviewer": R, "action": "correct"}, 422),
        ({"reviewer": " ", "action": "confirm"}, 422),
        ({"action": "confirm"}, 422),
        ({"reviewer": R, "action": "delete"}, 422),
    ],
)
def test_field_review_validation(
    e2e: Any,
    body: dict[str, Any],
    status: int,
) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    (pl,) = _upload_all(client, sid, [packing_pages()])
    field_id = fields(client, pl)["gross_weight"]["id"]
    assert_error_shape(client.post(f"/api/v1/fields/{field_id}/review", json=body), status)
    assert fields(client, pl)["gross_weight"]["review_status"] == "unreviewed"


# --- Exception lifecycle (AC-37) ---


def test_exception_lifecycle_rules(e2e: Any, db_session: Session) -> None:
    client, _, sid, _ = bundle(e2e)
    exc = exceptions(client, sid)[0]
    assert_error_shape(move(client, exc["id"], "resolved"), 409, "invalid_transition")
    assert_error_shape(
        client.post(f"/api/v1/exceptions/{exc['id']}/review", json={"status": "in_review"}), 422
    )  # no reviewer
    assert move(client, exc["id"], "in_review").json()["status"] == "in_review"
    assert_error_shape(move(client, exc["id"], "dismissed"), 422, "reason_required")
    assert_error_shape(move(client, exc["id"], "dismissed", reason="  "), 422, "reason_required")
    dismissed = move(client, exc["id"], "dismissed", reason="duplicate of carrier note").json()
    assert dismissed["status"] == "dismissed" and dismissed["dismiss_reason"]
    assert dismissed["reviewer"] == R and dismissed["status_changed_at"]
    assert_error_shape(move(client, exc["id"], "open"), 422, "note_required")
    reopened = move(client, exc["id"], "open", note="new evidence").json()
    assert reopened["status"] == "open" and reopened["dismiss_reason"] is None
    statuses = [
        a.after_value
        for a in db_session.scalars(
            select(ReviewAction)
            .where(ReviewAction.target_id == exc["id"])
            .order_by(ReviewAction.created_at)
        )
    ]
    assert statuses == ["in_review", "dismissed", "open"]
    changes = db_session.query(AuditEvent).filter_by(event_type="exception_status_changed").count()
    assert changes == 3
    assert_error_shape(move(client, "0" * 32, "in_review"), 404)


# --- Approval (AC-41) ---


def test_approval_rules(e2e: Any, db_session: Session) -> None:
    client, _, sid, _ = bundle(e2e)

    def approve() -> Any:
        return client.post(f"/api/v1/shipments/{sid}/approve", json={"reviewer": R})

    assert_error_shape(approve(), 409, "open_exceptions")
    first = exceptions(client, sid)[0]
    move(client, first["id"], "in_review")
    close_all_but = [e for e in exceptions(client, sid) if e["id"] != first["id"]]
    for exc in close_all_but:
        move(client, exc["id"], "in_review")
        move(client, exc["id"], "resolved")
    assert_error_shape(approve(), 409, "open_exceptions")  # in review still blocks
    move(client, first["id"], "resolved")
    failed = upload(client, sid, malformed_pdf(), "broken.pdf").json()
    assert failed["status"] == "failed"
    assert_error_shape(approve(), 409, "documents_not_ready")  # failed document blocks
    client.request(
        "DELETE",
        f"/api/v1/documents/{failed['id']}",
        json={"reviewer": R, "reason": "unreadable scan"},
    )
    assert_error_shape(client.post(f"/api/v1/shipments/{sid}/approve", json={}), 422)
    approved = approve()
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    assert db_session.query(AuditEvent).filter_by(event_type="shipment_approved").count() == 1


def test_queued_or_paused_documents_block_approval(e2e: Any, db_session: Session) -> None:
    client, _, sid, (ci, _, _) = bundle(e2e)
    close_all(client, sid)
    for status in (DocumentStatus.queued, DocumentStatus.paused, DocumentStatus.processing):
        db_session.execute(update(Document).where(Document.id == ci).values(status=status))
        db_session.commit()
        assert_error_shape(
            client.post(f"/api/v1/shipments/{sid}/approve", json={"reviewer": R}),
            409,
            "documents_not_ready",
        )


def test_empty_shipment_cannot_be_approved(e2e: Any) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    assert_error_shape(
        client.post(f"/api/v1/shipments/{sid}/approve", json={"reviewer": R}), 409, "no_documents"
    )


# --- Reprocess, pages and source changes (AC-11, AC-40, AC-72, AC-73) ---


def test_reprocess_keeps_human_value_and_flags_source_change(
    e2e: Any,
    db_session: Session,
) -> None:
    client, _, sid, (_, pl, _) = bundle(e2e)
    gross_mismatches = [
        e for e in exceptions(client, sid) if e["title"] == "Mismatch: gross_weight"
    ]
    assert len(gross_mismatches) == 2
    rows_before = db_session.query(ExtractedField).count()
    gross = fields(client, pl)["gross_weight"]
    client.post(
        f"/api/v1/fields/{gross['id']}/review",
        json={"reviewer": R, "action": "correct", "value": "520.0 kg"},
    )

    job = reprocess(client, pl)
    assert job["status"] == "succeeded"
    after = fields(client, pl)["gross_weight"]
    assert after["value"] == "520.0 kg" and after["review_status"] == "corrected"  # AC-40
    assert after["proposal_value"] == "600.0 kg"  # AI still reads 600: kept as a proposal
    db_session.expire_all()
    extracted = db_session.query(ExtractedField).filter_by(kind="extracted").count()
    assert extracted == rows_before  # AC-11: no duplicates
    flagged = {e["id"]: e for e in exceptions(client, sid)}
    for exc in gross_mismatches:  # AC-73: still open, flagged, audited
        assert flagged[exc["id"]]["status"] == "open"
        assert flagged[exc["id"]]["source_changed"] is True
    assert (
        db_session.query(AuditEvent).filter_by(event_type="exception_source_changed").count() == 2
    )
    proposal = [e for e in exceptions(client, sid) if e["source_type"] == "field_proposal"]
    assert len(proposal) == 1 and proposal[0]["severity"] == "low"

    # Restoring the old value restores the condition and clears the flag.
    client.post(
        f"/api/v1/fields/{gross['id']}/review",
        json={"reviewer": R, "action": "correct", "value": "600.0 kg"},
    )
    reprocess(client, pl)
    for exc in gross_mismatches:
        assert {e["id"]: e for e in exceptions(client, sid)}[exc["id"]]["source_changed"] is False
    assert (
        db_session.query(AuditEvent).filter_by(event_type="exception_source_restored").count() == 2
    )


def test_source_changed_exception_still_blocks_approval(e2e: Any) -> None:
    client, _, sid, (_, pl, _) = bundle(e2e)
    gross = fields(client, pl)["gross_weight"]
    client.post(
        f"/api/v1/fields/{gross['id']}/review",
        json={"reviewer": R, "action": "correct", "value": "520.0 kg"},
    )
    reprocess(client, pl)
    for exc in exceptions(client, sid):
        if not exc["source_changed"]:
            move(client, exc["id"], "in_review")
            move(client, exc["id"], "resolved")
    assert any(e["source_changed"] and e["status"] == "open" for e in exceptions(client, sid))
    assert_error_shape(
        client.post(f"/api/v1/shipments/{sid}/approve", json={"reviewer": R}),
        409,
        "open_exceptions",
    )


def test_reprocess_of_active_or_unknown_document(e2e: Any, db_session: Session) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    (pl,) = _upload_all(client, sid, [packing_pages()])
    db_session.execute(
        update(Document).where(Document.id == pl).values(status=DocumentStatus.processed)
    )
    db_session.commit()
    from cargomind.db.models import ProcessingJob

    db_session.add(
        ProcessingJob(
            document_id=pl, pipeline_version="x", status="paused", pause_reason="rate_limited"
        )
    )
    db_session.commit()
    assert_error_shape(
        client.post(f"/api/v1/documents/{pl}/reprocess", json={"reviewer": R}), 409, "job_active"
    )
    assert_error_shape(
        client.post(f"/api/v1/documents/{'0' * 32}/reprocess", json={"reviewer": R}), 404
    )
    assert_error_shape(client.post(f"/api/v1/documents/{pl}/reprocess", json={}), 422)


def test_failed_page_retried_on_reprocess_flags_source_change(e2e: Any) -> None:
    honest = HonestFake()
    state = {"broken": True}

    def responder(request: Any) -> Any:
        if state["broken"]:
            return honest.__class__(content=lambda r, n: "not json")(request)
        return honest(request)

    client, _ = e2e(responder)
    sid = create_shipment(client)
    (pl,) = _upload_all(client, sid, [packing_pages()])
    (failure,) = exceptions(client, sid)
    assert failure["source_type"] == "page_extraction_failure"
    state["broken"] = False
    assert reprocess(client, pl)["status"] == "succeeded"
    assert fields(client, pl)["gross_weight"]["raw_value"] == "520.0 kg"
    (after,) = exceptions(client, sid)
    assert after["status"] == "open" and after["source_changed"] is True


def test_document_pages_stored_and_reused(e2e: Any, db_session: Session) -> None:
    text_ = "\n".join(lading_pages()[0])
    ocr = FakeOcr([text_])
    client, _ = e2e(ocr=ocr, page_image_route="tesseract")  # route (a), ADR 0027
    sid = create_shipment(client)
    doc_id = upload(client, sid, make_png(), "scan.png", "image/png").json()["id"]
    wait_for(lambda: client.get(f"/api/v1/documents/{doc_id}").json()["status"] == "processed")
    (page,) = db_session.scalars(
        select(DocumentPage).where(DocumentPage.document_id == doc_id)
    ).all()
    assert page.source.value == "ocr" and page.text == text_ and len(page.text_sha256) == 64
    reprocess(client, doc_id)
    assert ocr.calls == 1  # stored text reused
    reprocess(client, doc_id, force_ocr=True)
    assert ocr.calls == 2  # repeated only when forced
    pdf_sid = create_shipment(client, "pdf")
    (pl,) = _upload_all(client, pdf_sid, [packing_pages()])
    db_session.expire_all()
    pdf_pages = db_session.scalars(select(DocumentPage).where(DocumentPage.document_id == pl)).all()
    assert [p.source.value for p in pdf_pages] == ["text_layer"]
    client.delete(f"/api/v1/shipments/{pdf_sid}")
    db_session.expire_all()
    assert (
        db_session.scalars(select(DocumentPage).where(DocumentPage.document_id == pl)).all() == []
    )  # deleted with the shipment


def test_page_text_never_in_logs_audit_or_export(e2e: Any, db_session: Session) -> None:
    marker = "PAGETEXTCANARY7733"  # on the page, but in no extracted field
    buf = _io.StringIO()
    handler = configure_logging("DEBUG", [], stream=buf)
    try:
        client, _ = e2e()
        sid = create_shipment(client)
        (pl,) = _upload_all(client, sid, [packing_pages(extra=[f"Remarks {marker}"])])
        assert (
            marker
            in db_session.scalars(
                select(DocumentPage.text).where(DocumentPage.document_id == pl)
            ).one()
        )
        exports = [
            client.get(f"/api/v1/shipments/{sid}/export?format={f}").text for f in ("json", "csv")
        ]
        audit = client.get(f"/api/v1/shipments/{sid}/audit?limit=200").text
    finally:
        logging.getLogger().removeHandler(handler)
    assert all(marker not in text for text in [*exports, audit, buf.getvalue()])


def test_approval_invalidated_by_later_finalization(e2e: Any, db_session: Session) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    (pl,) = _upload_all(client, sid, [packing_pages()])
    close_all(client, sid)
    assert (
        client.post(f"/api/v1/shipments/{sid}/approve", json={"reviewer": R}).json()["status"]
        == "approved"
    )
    reprocess(client, pl)
    assert client.get(f"/api/v1/shipments/{sid}").json()["status"] != "approved"
    assert (
        db_session.query(AuditEvent).filter_by(event_type="shipment_approval_invalidated").count()
        == 1
    )


# --- Document delete (AC-71) ---


def test_delete_only_failed_documents(e2e: Any, db_session: Session) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    (pl,) = _upload_all(client, sid, [packing_pages()])
    body = {"reviewer": R, "reason": "wrong file"}
    assert_error_shape(
        client.request("DELETE", f"/api/v1/documents/{pl}", json=body),
        409,
        "document_not_deletable",
    )
    failed = upload(client, sid, malformed_pdf(), "broken.pdf").json()
    for bad in ({"reviewer": R}, {"reason": "x"}, {"reviewer": R, "reason": " "}):
        assert_error_shape(
            client.request("DELETE", f"/api/v1/documents/{failed['id']}", json=bad), 422
        )
    stored = list(Path(client.app.state.container.settings.uploads_dir).iterdir())
    deleted = client.request("DELETE", f"/api/v1/documents/{failed['id']}", json=body)
    assert deleted.status_code == 200 and deleted.json() == {"id": failed["id"], "deleted": True}
    assert_error_shape(client.get(f"/api/v1/documents/{failed['id']}"), 404)
    remaining = list(Path(client.app.state.container.settings.uploads_dir).iterdir())
    assert len(remaining) == len(stored) - 1
    (event,) = (
        db_session.query(AuditEvent)
        .filter_by(event_type="document_deleted", document_id=failed["id"])
        .all()
    )
    assert event.actor == R and event.details["reason"] == "wrong file"
    assert db_session.query(AuditEvent).filter_by(document_id=failed["id"]).count() >= 2


# --- Audit listing ---


def test_audit_listing_paginates_and_survives_deletion(e2e: Any) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    _upload_all(client, sid, [packing_pages()])
    full = client.get(f"/api/v1/shipments/{sid}/audit?limit=200").json()
    assert full["total"] == len(full["items"]) >= 5
    page = client.get(f"/api/v1/shipments/{sid}/audit?limit=2&offset=1").json()
    assert [e["id"] for e in page["items"]] == [e["id"] for e in full["items"][1:3]]
    times = [e["created_at"] for e in full["items"]]
    assert times == sorted(times)
    client.delete(f"/api/v1/shipments/{sid}")
    after = client.get(f"/api/v1/shipments/{sid}/audit?limit=200").json()
    assert after["total"] > full["total"]
    assert_error_shape(client.get(f"/api/v1/shipments/{sid}/audit?limit=0"), 422)


# --- Export (AC-45 to AC-47, AC-74) ---


def test_committed_export_schema_matches_models() -> None:
    committed = (REPO / "docs" / "schemas" / "export-v1.schema.json").read_text()
    assert committed == schema_text(), "regenerate with: python -m cargomind.cli export-schema"


def test_json_export_validates_and_includes_open_exceptions(e2e: Any) -> None:
    client, _, sid, ids = bundle(e2e)
    response = client.get(f"/api/v1/shipments/{sid}/export")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert "attachment" in response.headers["content-disposition"]
    data = ShipmentExport.model_validate_json(response.text)  # strict: extra keys rejected
    assert data.approval.approved is False and data.shipment.status == "needs_review"
    assert data.approval.open_exception_count == len(data.exceptions) > 0
    assert "not an approval" in data.approval.statement
    assert {d.id for d in data.documents} == set(ids)
    every = [f for d in data.documents for f in d.fields]
    assert every and all(
        f.value_kind in {"human_confirmed", "uncertain", "validated", "ai_extracted"} for f in every
    )
    assert all(f.provider and f.model_version and f.prompt_version for f in every)


def test_csv_export_columns_rows_and_escaping(e2e: Any) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    pages = packing_pages()
    pages[0] = [
        line if not line.startswith("Shipper:") else 'Shipper: =HYPERLINK("http://x.invalid")'
        for line in pages[0]
    ]
    (pl,) = _upload_all(client, sid, [pages])
    response = client.get(f"/api/v1/shipments/{sid}/export?format=csv")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(response.text)))
    assert tuple(rows[0]) == CSV_COLUMNS
    assert len(rows) - 1 == len(client.get(f"/api/v1/documents/{pl}/fields").json())
    shipper = [r for r in rows[1:] if r[CSV_COLUMNS.index("field_path")] == "shipper.name"]
    assert shipper and all(r[CSV_COLUMNS.index("value")].startswith("'=") for r in shipper)
    assert_error_shape(client.get(f"/api/v1/shipments/{sid}/export?format=xml"), 422)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("=1+1", "'=1+1"),
        ("+x", "'+x"),
        ("-5", "'-5"),
        ("@cmd", "'@cmd"),
        ("\tA", "'\tA"),
        ("\rA", "'\rA"),
        ("safe", "safe"),
        (None, ""),
        (True, "true"),
    ],
)
def test_csv_cell_escaping(value: object, expected: str) -> None:
    assert csv_cell(value) == expected


def test_export_after_approval_reports_approved(e2e: Any) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    _upload_all(client, sid, [packing_pages()])
    close_all(client, sid)
    client.post(f"/api/v1/shipments/{sid}/approve", json={"reviewer": R})
    data = ShipmentExport.model_validate_json(client.get(f"/api/v1/shipments/{sid}/export").text)
    assert data.approval.approved is True and data.approval.open_exception_count == 0


# --- Value kinds (AC-74) ---


def _field(**kw: Any) -> ExtractedField:
    base: dict[str, Any] = {
        "review_status": ReviewStatus.unreviewed,
        "uncertain": False,
        "excerpt_verified": True,
    }
    base.update(kw)
    return ExtractedField(**base)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("kw", "rules", "recs", "kind"),
    [
        (
            {"review_status": ReviewStatus.corrected, "uncertain": True},
            ["fail"],
            [],
            "human_confirmed",
        ),  # human beats uncertain and failures
        ({"review_status": ReviewStatus.confirmed}, [], [], "human_confirmed"),
        ({"uncertain": True}, ["pass"], ["match"], "uncertain"),  # uncertain beats validated
        ({}, ["pass"], ["match"], "validated"),
        ({}, [], ["match"], "validated"),
        ({}, [], [], "ai_extracted"),  # verified but nothing checks it
        ({}, ["pass"], ["mismatch"], "ai_extracted"),
        ({}, ["fail"], [], "ai_extracted"),
        ({"excerpt_verified": False}, ["pass"], [], "ai_extracted"),
        ({"excerpt_verified": None}, ["pass"], [], "ai_extracted"),
    ],
)
def test_value_kind_precedence(
    kw: dict[str, Any], rules: list[str], recs: list[str], kind: str
) -> None:
    assert value_kind(_field(**kw), rules, recs) == kind


def test_value_kinds_in_api(e2e: Any) -> None:
    client, _, _, (ci, pl, _) = bundle(e2e)
    pl_fields = fields(client, pl)
    assert pl_fields["gross_weight"]["value_kind"] == "ai_extracted"  # mismatched
    assert pl_fields["net_weight"]["value_kind"] == "validated"  # matched, excerpt verified
    assert fields(client, ci)["invoice_date"]["value_kind"] == "ai_extracted"  # no checks


# --- Full flow ---


def test_full_review_flow(e2e: Any, db_session: Session) -> None:
    client, _, sid, (_, pl, _) = bundle(e2e)
    initial = exceptions(client, sid)
    assert initial and all(e["status"] == "open" for e in initial)

    gross = fields(client, pl)["gross_weight"]
    client.post(
        f"/api/v1/fields/{gross['id']}/review",
        json={"reviewer": R, "action": "correct", "value": "520.0 kg", "note": "carrier confirmed"},
    )
    assert reprocess(client, pl)["status"] == "succeeded"
    assert fields(client, pl)["gross_weight"]["value"] == "520.0 kg"
    after = exceptions(client, sid)
    assert any(e["source_changed"] for e in after)
    assert all(e["status"] == "open" for e in after)  # nothing closed automatically

    for i, exc in enumerate(exceptions(client, sid)):
        move(client, exc["id"], "in_review")
        if i % 2:
            move(client, exc["id"], "dismissed", reason="explained by correction")
        else:
            move(client, exc["id"], "resolved", note="verified")
    approved = client.post(
        f"/api/v1/shipments/{sid}/approve", json={"reviewer": R, "note": "all checks done"}
    )
    assert approved.status_code == 200 and approved.json()["status"] == "approved"

    data = ShipmentExport.model_validate_json(client.get(f"/api/v1/shipments/{sid}/export").text)
    assert data.approval.approved is True
    assert {e.status for e in data.exceptions} <= {"resolved", "dismissed"}
    pl_doc = next(d for d in data.documents if d.id == pl)
    gross_export = next(f for f in pl_doc.fields if f.field_path == "gross_weight" and f.raw_value)
    assert (gross_export.value, gross_export.value_kind, gross_export.raw_value) == (
        "520.0 kg",
        "human_confirmed",
        "600.0 kg",
    )
    types = {e.event_type for e in db_session.query(AuditEvent).filter_by(shipment_id=sid)}
    assert {
        "field_reviewed",
        "document_reprocess_requested",
        "exception_source_changed",
        "exception_status_changed",
        "shipment_approved",
    } <= types
    open_left = db_session.scalars(
        select(ShipmentException).where(
            ShipmentException.shipment_id == sid,
            ShipmentException.status.in_([ExceptionStatus.open, ExceptionStatus.in_review]),
        )
    ).all()
    assert open_left == []


# --- AC-75: ambiguous corrections rejected ---


@pytest.mark.parametrize(
    ("path", "value", "hint"),
    [
        ("gross_weight", "1,000 kg", "kg, lb or t"),  # 1000 or 1.000?
        ("gross_weight", "520", "kg, lb or t"),  # no unit
        ("package_count", "1.000", "whole number"),  # ambiguous separator
        ("total_quantity", "1,234 PCS", "unambiguous separators"),
        ("container_numbers[0]", "CSQU-30", "CSQU3054383"),
        ("po_number", "   ", None),  # blank: rejected by the value check
    ],
)
def test_ambiguous_correction_rejected(
    e2e: Any, db_session: Session, path: str, value: str, hint: str | None
) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    (pl,) = _upload_all(client, sid, [packing_pages()])
    target = fields(client, pl)[path]
    response = client.post(
        f"/api/v1/fields/{target['id']}/review",
        json={"reviewer": R, "action": "correct", "value": value},
    )
    assert_error_shape(response, 422)
    if hint is not None:
        assert response.json()["error"]["code"] == "ambiguous_value"
        assert hint in response.json()["error"]["message"]
    after = fields(client, pl)[path]
    assert after["review_status"] == "unreviewed" and after["human_value"] is None
    assert db_session.query(ReviewAction).count() == 0


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("gross_weight", "1,000.0 kg"),
        ("gross_weight", "1000 kg"),
        ("package_count", "12"),
        ("container_numbers[0]", "CSQU3054383"),
        ("total_quantity", "1,234.0 PCS"),
    ],
)
def test_unambiguous_correction_accepted_and_comparable(e2e: Any, path: str, value: str) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    (pl,) = _upload_all(client, sid, [packing_pages()])
    target = fields(client, pl)[path]
    response = client.post(
        f"/api/v1/fields/{target['id']}/review",
        json={"reviewer": R, "action": "correct", "value": value},
    )
    assert response.status_code == 200, response.text
    assert response.json()["human_value"] == value


def test_date_correction_requires_unambiguous_date(e2e: Any) -> None:
    client, _ = e2e()
    sid = create_shipment(client)
    (ci,) = _upload_all(client, sid, [invoice_pages()])
    date_field = fields(client, ci)["invoice_date"]
    bad = client.post(
        f"/api/v1/fields/{date_field['id']}/review",
        json={"reviewer": R, "action": "correct", "value": "03/04/2026"},
    )
    assert_error_shape(bad, 422, "ambiguous_value")
    assert "YYYY-MM-DD" in bad.json()["error"]["message"]
    ok = client.post(
        f"/api/v1/fields/{date_field['id']}/review",
        json={"reviewer": R, "action": "correct", "value": "2026-04-03"},
    )
    assert ok.status_code == 200


def test_corrected_weight_reconciles_instead_of_not_comparable(e2e: Any) -> None:
    client, _, sid, (_, pl, _) = bundle(e2e)
    gross = fields(client, pl)["gross_weight"]
    client.post(
        f"/api/v1/fields/{gross['id']}/review",
        json={"reviewer": R, "action": "correct", "value": "520.0 kg"},
    )
    reprocess(client, pl)
    statuses = {
        r["status"]
        for r in client.get(f"/api/v1/shipments/{sid}/reconciliation").json()
        if r["canonical_field"] == "gross_weight"
    }
    assert statuses == {"match"}


# --- AC-45: JSON export validated against the committed schema with jsonschema ---


def _committed_schema() -> dict[str, Any]:
    return dict(json.loads((REPO / "docs" / "schemas" / "export-v1.schema.json").read_text()))


def test_json_export_validates_against_committed_schema_file(e2e: Any) -> None:
    from jsonschema import Draft202012Validator

    schema = _committed_schema()
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    client, _, sid, _ = bundle(e2e)
    document = json.loads(client.get(f"/api/v1/shipments/{sid}/export").text)
    errors = sorted(validator.iter_errors(document), key=lambda e: list(e.path))
    assert errors == []

    # The schema really constrains the document (independent of the pydantic models).
    tampered = json.loads(json.dumps(document))
    tampered["approval"]["approved"] = "yes"
    tampered["unexpected"] = 1
    tampered["documents"][0]["fields"][0]["value_kind"] = "trusted"
    del tampered["exceptions"]
    messages = [e.message for e in validator.iter_errors(tampered)]
    assert len(messages) >= 4
