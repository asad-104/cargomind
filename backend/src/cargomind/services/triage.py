"""Read-only views for review triage (spec AC-94 to AC-96; ADR 0039): the reconciliation
matrix, exception rows with their context, one exception's source and lifecycle, and a
shipment's approval state.

Nothing here writes. Every value comes from stored rows (fields, validation and
reconciliation results, exceptions, review actions, audit events); nothing is inferred
beyond joining them. The approval blockers use the same conditions, in the same order, as
`review.approve_shipment`; a test keeps the two in step. No pipeline or eval code imports
this module.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from cargomind.db.enums import (
    ExceptionSourceType,
    ExceptionStatus,
    ReviewActionType,
    Severity,
    ShipmentStatus,
)
from cargomind.db.models import (
    AuditEvent,
    Document,
    ExtractedField,
    ProcessingJob,
    ReconciliationResult,
    ReviewAction,
    Shipment,
    ShipmentException,
    ValidationResult,
)
from cargomind.services.errors import NotFoundError
from cargomind.services.fields import exception_dict, field_views
from cargomind.services.review import BLOCKING_DOCUMENT_STATUSES
from cargomind.services.shipments import get_shipment_model
from cargomind.services.versions import PIPELINE_VERSION

#: Worst first: a row's status is its worst pair.
STATUS_ORDER = ("mismatch", "missing_value", "needs_review", "not_comparable", "match")
#: Rows follow the order a reviewer reads a shipment: references, parties, route, totals.
FIELD_ORDER = (
    "invoice_number",
    "po_number",
    "bl_number",
    "shipper",
    "consignee",
    "origin",
    "destination",
    "currency",
    "container_numbers",
    "package_count",
    "total_quantity",
    "gross_weight",
    "net_weight",
)
SEVERITY_ORDER = ("critical", "high", "medium", "low")
STATUS_FLOW = ("open", "in_review", "resolved", "dismissed")
OPEN = (ExceptionStatus.open, ExceptionStatus.in_review)

_DOC_ID = re.compile(r"\b[0-9a-f]{32}\b")
_FAILED_PAGE = re.compile(r"extraction failed on page (\d+) of document ([0-9a-f]{32})")


def _named(text: str, names: dict[str, str]) -> str:
    """Show filenames instead of internal document IDs in stored explanations."""
    return _DOC_ID.sub(lambda m: names.get(m.group(0), m.group(0)), text)


def _docs(shipment: Shipment) -> list[Document]:
    return sorted(shipment.documents, key=lambda d: (d.created_at, d.original_filename))


def _evidence(view: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    """One field's value and evidence, as stored."""
    return {
        "field_id": view["id"],
        "document_id": view["document_id"],
        "document_name": names.get(view["document_id"], ""),
        "page": view["page_number"],
        "field_path": view["field_path"],
        "value": view["value"],
        "normalized_value": view["normalized_value"],
        "raw_value": view["raw_value"],
        "human_value": view["human_value"],
        "value_kind": view["value_kind"],
        "review_status": view["review_status"],
        "source_excerpt": view["source_excerpt"],
        "excerpt_verified": view["excerpt_verified"],
        "excerpt_match_type": view["excerpt_match_type"],
        "uncertain_reason": view["uncertain_reason"],
    }


def _views(session: Session, document_ids: list[str]) -> dict[str, dict[str, Any]]:
    return {v["id"]: v for v in field_views(session, document_ids)}


# --- Reconciliation matrix (AC-94) -------------------------------------------------------


def _field_rank(name: str) -> tuple[int, str]:
    return (FIELD_ORDER.index(name) if name in FIELD_ORDER else len(FIELD_ORDER), name)


def reconciliation_matrix(session: Session, shipment_id: str) -> dict[str, Any]:
    shipment = get_shipment_model(session, shipment_id)
    docs = _docs(shipment)
    names = {d.id: d.original_filename for d in docs}
    views = _views(session, [d.id for d in docs])
    results = session.scalars(
        select(ReconciliationResult).where(
            ReconciliationResult.shipment_id == shipment_id,
            ReconciliationResult.pipeline_version == PIPELINE_VERSION,
        )
    ).all()
    by_field: dict[str, list[ReconciliationResult]] = defaultdict(list)
    for r in results:
        by_field[r.canonical_field].append(r)
    rows = []
    for name in sorted(by_field, key=_field_rank):
        pairs = sorted(
            by_field[name],
            key=lambda r: (
                STATUS_ORDER.index(r.status.value),
                names.get(r.document_a_id, ""),
                names.get(r.document_b_id, ""),
            ),
        )
        cells: dict[str, dict[str, Any]] = {}
        for r in pairs:
            for doc_id, field_id, value in (
                (r.document_a_id, r.field_a_id, r.value_a),
                (r.document_b_id, r.field_b_id, r.value_b),
            ):
                if field_id and field_id in views:
                    cells[doc_id] = {
                        "state": "value",
                        "evidence": _evidence(views[field_id], names),
                    }
                    continue
                if doc_id in cells:
                    continue
                failed = _FAILED_PAGE.search(r.explanation)
                if failed and failed.group(2) == doc_id:
                    cells[doc_id] = {
                        "state": "not_comparable",
                        "reason": f"Extraction failed on page {failed.group(1)}",
                    }
                elif value is None:
                    cells[doc_id] = {"state": "missing", "reason": "Not stated on this document"}
        counts = {s: 0 for s in STATUS_ORDER}
        for r in pairs:
            counts[r.status.value] += 1
        rows.append(
            {
                "canonical_field": name,
                "status": pairs[0].status.value,
                "counts": counts,
                "cells": cells,
                "pairs": [
                    {
                        "result_id": r.id,
                        "status": r.status.value,
                        "explanation": _named(r.explanation, names),
                        "document_a_id": r.document_a_id,
                        "document_b_id": r.document_b_id,
                        "value_a": r.value_a,
                        "value_b": r.value_b,
                        "a": _evidence(views[r.field_a_id], names)
                        if r.field_a_id in views
                        else None,
                        "b": _evidence(views[r.field_b_id], names)
                        if r.field_b_id in views
                        else None,
                    }
                    for r in pairs
                ],
            }
        )
    return {
        "shipment_id": shipment_id,
        "documents": [
            {
                "id": d.id,
                "filename": d.original_filename,
                "doc_type": d.doc_type.value if d.doc_type else None,
                "status": d.status.value,
            }
            for d in docs
        ],
        "rows": rows,
    }


# --- Exception rows and detail (AC-95) ---------------------------------------------------


def _context(session: Session, excs: list[ShipmentException]) -> dict[str, dict[str, Any]]:
    """Kind, field and documents for each exception, from its natural source key."""
    field_ids: set[str] = set()
    val_keys: set[tuple[str, str]] = set()
    parsed: dict[str, dict[str, Any]] = {}
    for e in excs:
        key = e.source_id
        if e.source_type == ExceptionSourceType.validation_result:
            doc_id, _, rest = key.partition(":")
            rule_id, _, subject = rest.partition(":")
            parsed[e.id] = {"kind": "validation", "documents": [doc_id], "rule_id": rule_id}
            val_keys.add((doc_id, rule_id))
            parsed[e.id]["subject"] = subject
        elif e.source_type == ExceptionSourceType.reconciliation_result:
            a, b, field = [*key.split(":", 2), "", ""][:3]
            parsed[e.id] = {"kind": "reconciliation", "documents": [a, b], "field": field}
        elif e.source_type == ExceptionSourceType.page_extraction_failure:
            doc_id, _, page = key.rpartition(":p")
            parsed[e.id] = {
                "kind": "page_failure",
                "documents": [doc_id],
                "page": int(page) if page.isdigit() else None,
            }
        else:  # field_proposal
            fid = key.removeprefix("proposal:")
            field_ids.add(fid)
            parsed[e.id] = {"kind": "proposal", "documents": [e.document_id or ""], "field_id": fid}
    if val_keys:
        for v in session.scalars(
            select(ValidationResult).where(
                ValidationResult.document_id.in_({d for d, _ in val_keys}),
                ValidationResult.pipeline_version == PIPELINE_VERSION,
            )
        ):
            for ctx in parsed.values():
                if (
                    ctx["kind"] == "validation"
                    and ctx["documents"][0] == v.document_id
                    and ctx["rule_id"] == v.rule_id
                    and v.subject_key.startswith(ctx["subject"])
                ):
                    ctx["validation_id"] = v.id
                    ctx["field_ids"] = list(v.field_ids)
                    field_ids.update(v.field_ids)
    paths = {
        f.id: f.field_path
        for f in session.scalars(select(ExtractedField).where(ExtractedField.id.in_(field_ids)))
    }
    for ctx in parsed.values():
        if ctx["kind"] == "validation":
            ctx["fields"] = [paths[f] for f in ctx.get("field_ids", []) if f in paths]
        elif ctx["kind"] == "proposal":
            ctx["fields"] = [paths[ctx["field_id"]]] if ctx["field_id"] in paths else []
        elif ctx["kind"] == "reconciliation":
            ctx["fields"] = [ctx["field"]]
        else:
            ctx["fields"] = []
    return parsed


def _row(
    e: ShipmentException, ctx: dict[str, Any], names: dict[str, str], shipment_name: str
) -> dict[str, Any]:
    data = exception_dict(e)
    data["explanation"] = _named(e.explanation, names)
    data["title"] = _named(e.title, names)
    data["kind"] = ctx["kind"]
    data["fields"] = ctx["fields"]
    data["page"] = ctx.get("page")
    data["rule_id"] = ctx.get("rule_id")
    data["documents"] = sorted(
        ({"id": d, "filename": names[d]} for d in ctx["documents"] if d in names),
        key=lambda d: d["filename"],
    )
    data["shipment_name"] = shipment_name
    return data


def _matches(row: dict[str, Any], q: str) -> bool:
    hay = " ".join(
        [
            row["title"],
            row["explanation"],
            row["shipment_name"],
            row["rule_id"] or "",
            *row["fields"],
            *(d["filename"] for d in row["documents"]),
        ]
    )
    return q.casefold() in hay.casefold()


def exception_rows(
    session: Session,
    shipment_id: str | None,
    statuses: list[ExceptionStatus],
    severities: list[Severity],
    q: str | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    """Exceptions (one shipment, or all) with their context: active before closed, then worst
    and oldest first.

    `counts` cover the whole scope (the shipment, or all) before filters, so filter chips
    can show how many each would show."""
    stmt = select(ShipmentException)
    if shipment_id is not None:
        get_shipment_model(session, shipment_id)
        stmt = stmt.where(ShipmentException.shipment_id == shipment_id)
    excs = list(session.scalars(stmt))
    ship_ids = {e.shipment_id for e in excs}
    shipments = {
        s.id: s for s in session.scalars(select(Shipment).where(Shipment.id.in_(ship_ids)))
    }
    names = {
        d.id: d.original_filename
        for d in session.scalars(select(Document).where(Document.shipment_id.in_(ship_ids)))
    }
    ctx = _context(session, excs)
    rows = [_row(e, ctx[e.id], names, shipments[e.shipment_id].name) for e in excs]
    counts = {
        "status": {s: sum(r["status"] == s for r in rows) for s in STATUS_FLOW},
        "severity": {s: sum(r["severity"] == s for r in rows) for s in SEVERITY_ORDER},
        "source_changed": sum(
            r["source_changed"] and r["status"] in ("open", "in_review") for r in rows
        ),
    }
    if statuses:
        wanted = {s.value for s in statuses}
        rows = [r for r in rows if r["status"] in wanted]
    if severities:
        wanted = {s.value for s in severities}
        rows = [r for r in rows if r["severity"] in wanted]
    if q and q.strip():
        rows = [r for r in rows if _matches(r, q.strip())]
    # Active (open or in review) first, then closed; within each, worst and oldest first. A
    # row does not move when it is started, so keyboard triage keeps its place.
    rows.sort(
        key=lambda r: (
            r["status"] not in ("open", "in_review"),
            SEVERITY_ORDER.index(r["severity"]),
            r["created_at"],
            r["id"],
        )
    )
    return {"items": rows[offset : offset + limit], "total": len(rows), "counts": counts}


def _source(
    session: Session, e: ShipmentException, ctx: dict[str, Any], names: dict[str, str]
) -> dict[str, Any] | None:
    """The stored result behind the exception, as it is now; None if it no longer exists."""
    doc_ids = [
        d.id for d in session.scalars(select(Document).where(Document.shipment_id == e.shipment_id))
    ]
    if ctx["kind"] == "validation":
        v = (
            session.get(ValidationResult, ctx["validation_id"])
            if ctx.get("validation_id")
            else None
        )
        if v is None:
            return None
        views = _views(session, [v.document_id])
        return {
            "kind": "validation",
            "rule_id": v.rule_id,
            "rule_name": v.rule_name,
            "result": v.result.value,
            "severity": v.severity.value,
            "explanation": _named(v.explanation, names),
            "expected": v.expected,
            "actual": v.actual,
            "fields": [_evidence(views[f], names) for f in v.field_ids if f in views],
        }
    if ctx["kind"] == "reconciliation":
        a, b = ctx["documents"]
        r = session.scalar(
            select(ReconciliationResult).where(
                ReconciliationResult.shipment_id == e.shipment_id,
                ReconciliationResult.canonical_field == ctx["field"],
                ReconciliationResult.document_a_id == a,
                ReconciliationResult.document_b_id == b,
                ReconciliationResult.pipeline_version == PIPELINE_VERSION,
            )
        )
        if r is None:
            return None
        views = _views(session, doc_ids)
        return {
            "kind": "reconciliation",
            "canonical_field": r.canonical_field,
            "status": r.status.value,
            "explanation": _named(r.explanation, names),
            "value_a": r.value_a,
            "value_b": r.value_b,
            "document_a_id": a,
            "document_b_id": b,
            "a": _evidence(views[r.field_a_id], names) if r.field_a_id in views else None,
            "b": _evidence(views[r.field_b_id], names) if r.field_b_id in views else None,
        }
    if ctx["kind"] == "proposal":
        views = _views(session, [e.document_id] if e.document_id else [])
        target = views.get(ctx["field_id"])
        if target is None:
            return None
        return {
            "kind": "proposal",
            "field": _evidence(target, names),
            "proposal_value": target["proposal_value"],
        }
    doc = ctx["documents"][0]
    return {
        "kind": "page_failure",
        "document_id": doc,
        "document_name": names.get(doc, ""),
        "page": ctx.get("page"),
        "explanation": _named(e.explanation, names),
    }


def exception_detail(session: Session, exception_id: str) -> dict[str, Any]:
    e = session.get(ShipmentException, exception_id)
    if e is None:
        raise NotFoundError("Exception not found")
    shipment = get_shipment_model(session, e.shipment_id)
    names = {d.id: d.original_filename for d in shipment.documents}
    ctx = _context(session, [e])[e.id]
    history: list[dict[str, Any]] = [
        {
            "at": e.created_at,
            "event": "created",
            "actor": "pipeline",
            "note": None,
            "from_status": None,
            "to_status": "open",
        }
    ]
    for a in session.scalars(
        select(ReviewAction).where(
            ReviewAction.target_type == "exception",
            ReviewAction.target_id == e.id,
            ReviewAction.action_type == ReviewActionType.change_exception_status,
        )
    ):
        history.append(
            {
                "at": a.created_at,
                "event": "status_changed",
                "actor": a.reviewer,
                "note": a.note,
                "from_status": a.before_value,
                "to_status": a.after_value,
            }
        )
    for ev in session.scalars(
        select(AuditEvent).where(
            AuditEvent.entity_type == "exception",
            AuditEvent.entity_id == e.id,
            AuditEvent.event_type.in_(["exception_source_changed", "exception_source_restored"]),
        )
    ):
        history.append(
            {
                "at": ev.created_at,
                "event": ev.event_type.removeprefix("exception_"),
                "actor": ev.actor,
                "note": None,
                "from_status": None,
                "to_status": None,
            }
        )
    history.sort(key=lambda h: h["at"])
    return {
        **_row(e, ctx, names, shipment.name),
        "source": _source(session, e, ctx, names),
        "history": history,
    }


# --- Approval state (AC-96) --------------------------------------------------------------


def approval_state(session: Session, shipment_id: str) -> dict[str, Any]:
    """What approval would say now. The blockers are those `approve_shipment` checks, in its
    order (no documents, then open or in-review exceptions, then documents not ready), but all
    of them at once, each with the items that cause it. `api_code` is the 409 code an approve
    request would receive now (None if it would succeed)."""
    shipment = get_shipment_model(session, shipment_id)
    docs = _docs(shipment)
    names = {d.id: d.original_filename for d in docs}
    blockers: list[dict[str, Any]] = []
    if not docs:
        blockers.append({"code": "no_documents", "items": []})
    open_excs = sorted(
        session.scalars(
            select(ShipmentException).where(
                ShipmentException.shipment_id == shipment_id,
                ShipmentException.status.in_(OPEN),
            )
        ),
        key=lambda e: (SEVERITY_ORDER.index(e.severity.value), e.created_at, e.id),
    )
    ctx = _context(session, open_excs)
    for code, group in (
        ("open_exceptions", [e for e in open_excs if not e.source_changed]),
        ("source_changed", [e for e in open_excs if e.source_changed]),
    ):
        if group:
            blockers.append(
                {
                    "code": code,
                    "items": [
                        {
                            "kind": "exception",
                            "id": e.id,
                            "label": _named(e.title, names),
                            "status": e.status.value,
                            "severity": e.severity.value,
                            "exception_kind": ctx[e.id]["kind"],
                            "fields": ctx[e.id]["fields"],
                            "page": ctx[e.id].get("page"),
                            "rule_id": ctx[e.id].get("rule_id"),
                            "documents": sorted(
                                names[d] for d in ctx[e.id]["documents"] if d in names
                            ),
                        }
                        for e in group
                    ],
                }
            )
    blocking_docs = [d for d in docs if d.status in BLOCKING_DOCUMENT_STATUSES]
    pauses: dict[str, str | None] = {}
    for job in session.scalars(
        select(ProcessingJob)
        .where(ProcessingJob.document_id.in_([d.id for d in blocking_docs]))
        .order_by(ProcessingJob.created_at)
    ):
        pauses[job.document_id] = job.pause_reason  # the newest job wins
    if blocking_docs:
        blockers.append(
            {
                "code": "documents_not_ready",
                "items": [
                    {
                        "kind": "document",
                        "id": d.id,
                        "label": d.original_filename,
                        "status": d.status.value,
                        "severity": None,
                        "reason": d.failure_reason,
                        "pause_reason": pauses.get(d.id),
                    }
                    for d in blocking_docs
                ],
            }
        )
    api_code = None
    if not docs:
        api_code = "no_documents"
    elif open_excs:
        api_code = "open_exceptions"
    elif blocking_docs:
        api_code = "documents_not_ready"
    last_approval = session.scalars(
        select(ReviewAction)
        .where(
            ReviewAction.shipment_id == shipment_id,
            ReviewAction.action_type == ReviewActionType.approve_shipment,
        )
        .order_by(ReviewAction.created_at.desc())
        .limit(1)
    ).first()
    removed = None
    if last_approval is not None and shipment.status != ShipmentStatus.approved:
        event = session.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.shipment_id == shipment_id,
                AuditEvent.event_type == "shipment_approval_invalidated",
                AuditEvent.created_at >= last_approval.created_at,
            )
            .order_by(AuditEvent.created_at.desc())
            .limit(1)
        ).first()
        if event is not None:
            removed = {
                "at": event.created_at,
                "document_id": event.document_id,
                "document_name": names.get(event.document_id or ""),
                "reason": str(event.details.get("reason", "")),
            }
    return {
        "shipment_id": shipment_id,
        "status": shipment.status.value,
        "approved": shipment.status == ShipmentStatus.approved,
        "ready": api_code is None,
        "api_code": api_code,
        "blockers": blockers,
        "last_approval": {
            "reviewer": last_approval.reviewer,
            "at": last_approval.created_at,
            "note": last_approval.note,
        }
        if last_approval is not None
        else None,
        "approval_removed": removed,
    }
