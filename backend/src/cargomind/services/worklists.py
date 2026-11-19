"""Read-only work lists across shipments (spec AC-97 to AC-99; ADR 0040): the activity
timeline with filters, every document with its status, and the review queue.

Nothing here writes. Every row comes from stored rows (audit events, documents, jobs,
extracted fields, reconciliation results, exceptions), joined and filtered; nothing is
inferred. Audit `details` hold identifiers and metadata only (AC-44), so activity rows never
carry document content. No pipeline or eval code imports this module.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import func, literal_column, or_, select
from sqlalchemy.orm import Session

from cargomind.db.enums import (
    DocumentStatus,
    ExceptionSourceType,
    ExceptionStatus,
    FieldKind,
    ReconciliationStatus,
    ReviewStatus,
)
from cargomind.db.models import (
    AuditEvent,
    Document,
    ExtractedField,
    ProcessingJob,
    ReconciliationResult,
    Shipment,
    ShipmentException,
)
from cargomind.services.review import audit_dict
from cargomind.services.shipments import get_shipment_model
from cargomind.services.versions import PIPELINE_VERSION

ACTIVE = (ExceptionStatus.open, ExceptionStatus.in_review)

#: Review-queue kinds, most urgent first (the queue's priority order).
#: - failed_page: a page has no extracted values at all; a person must reprocess or accept.
#: - proposal: a reprocess produced an AI value that differs from a human-confirmed one.
#: - needs_review: a comparison could not be made reliably (an uncertain value).
#: - uncertain_field: a value whose evidence could not be verified, not yet reviewed.
QUEUE_KINDS = ("failed_page", "proposal", "needs_review", "uncertain_field")
SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _pairs(session: Session, stmt: Any) -> dict[Any, Any]:
    return {key: value for key, value in session.execute(stmt)}


def _names(
    session: Session, shipment_ids: set[str], document_ids: set[str]
) -> tuple[dict[str, str], dict[str, str]]:
    shipments = (
        _pairs(session, select(Shipment.id, Shipment.name).where(Shipment.id.in_(shipment_ids)))
        if shipment_ids
        else {}
    )
    documents = (
        _pairs(
            session,
            select(Document.id, Document.original_filename).where(Document.id.in_(document_ids)),
        )
        if document_ids
        else {}
    )
    return shipments, documents


# --- Activity (AC-97) --------------------------------------------------------------------


def activity(
    session: Session,
    shipment_id: str | None,
    event_types: list[str],
    actors: list[str],
    limit: int,
    offset: int,
) -> dict[str, Any]:
    """Audit events, newest first (events with the same timestamp in reverse order of
    writing, via SQLite's rowid), filtered by event type and actor. The facet counts cover
    the whole scope (one shipment, or all) before the type and actor filters, so a filter
    never hides its own alternatives. Events of deleted shipments stay listed."""
    scope = select(AuditEvent)
    if shipment_id is not None:
        scope = scope.where(AuditEvent.shipment_id == shipment_id)
    sub = scope.subquery()
    facets_types = Counter(
        {
            str(t): int(n)
            for t, n in session.execute(
                select(sub.c.event_type, func.count()).group_by(sub.c.event_type)
            )
        }
    )
    facets_actors = Counter(
        {
            str(a): int(n)
            for a, n in session.execute(select(sub.c.actor, func.count()).group_by(sub.c.actor))
        }
    )
    stmt = scope
    if event_types:
        stmt = stmt.where(AuditEvent.event_type.in_(event_types))
    if actors:
        stmt = stmt.where(AuditEvent.actor.in_(actors))
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        session.scalars(
            stmt.order_by(AuditEvent.created_at.desc(), literal_column("audit_events.rowid").desc())
            .limit(limit)
            .offset(offset)
        )
    )
    shipments, documents = _names(
        session,
        {e.shipment_id for e in rows if e.shipment_id},
        {e.document_id for e in rows if e.document_id},
    )
    items = []
    for e in rows:
        item = audit_dict(e)
        item["shipment_name"] = shipments.get(e.shipment_id) if e.shipment_id else None
        item["document_name"] = documents.get(e.document_id) if e.document_id else None
        items.append(item)
    return {
        "items": items,
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "event_types": dict(sorted(facets_types.items())),
        "actors": dict(sorted(facets_actors.items())),
    }


# --- Documents across shipments (AC-98) --------------------------------------------------


def document_rows(
    session: Session,
    statuses: list[DocumentStatus],
    doc_types: list[str],
    q: str | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    """Every document with its shipment, status, type, pages and review counts. The status
    and type counts are taken before those filters (a search narrows them)."""
    base = select(Document, Shipment.name).join(Shipment, Shipment.id == Document.shipment_id)
    if q:
        like = f"%{q.strip()}%"
        base = base.where(or_(Document.original_filename.ilike(like), Shipment.name.ilike(like)))
    sub = base.with_only_columns(Document.status, Document.doc_type).subquery()
    by_status = {
        str(getattr(s, "value", s)): int(n)
        for s, n in session.execute(select(sub.c.status, func.count()).group_by(sub.c.status))
    }
    by_type = {
        (str(getattr(t, "value", t)) if t is not None else "unclassified"): int(n)
        for t, n in session.execute(select(sub.c.doc_type, func.count()).group_by(sub.c.doc_type))
    }
    stmt = base
    if statuses:
        stmt = stmt.where(Document.status.in_(statuses))
    if doc_types:
        wanted = [t for t in doc_types if t != "unclassified"]
        clauses = [Document.doc_type.in_(wanted)] if wanted else []
        if "unclassified" in doc_types:
            clauses.append(Document.doc_type.is_(None))
        stmt = stmt.where(or_(*clauses))
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.execute(
        stmt.order_by(Document.created_at.desc(), Document.id).limit(limit).offset(offset)
    ).all()
    ids = [d.id for d, _ in rows]
    uncertain = _pairs(
        session,
        select(ExtractedField.document_id, func.count())
        .where(
            ExtractedField.document_id.in_(ids),
            ExtractedField.kind == FieldKind.extracted,
            ExtractedField.pipeline_version == PIPELINE_VERSION,
            ExtractedField.uncertain.is_(True),
            ExtractedField.review_status == ReviewStatus.unreviewed,
        )
        .group_by(ExtractedField.document_id),
    )
    failed_pages = _pairs(
        session,
        select(ShipmentException.document_id, func.count())
        .where(
            ShipmentException.document_id.in_(ids),
            ShipmentException.source_type == ExceptionSourceType.page_extraction_failure,
            ShipmentException.status.in_(ACTIVE),
        )
        .group_by(ShipmentException.document_id),
    )
    pause: dict[str, str | None] = {}
    for doc_id, reason in session.execute(
        select(ProcessingJob.document_id, ProcessingJob.pause_reason)
        .where(ProcessingJob.document_id.in_(ids))
        .order_by(ProcessingJob.created_at)
    ):
        pause[doc_id] = reason  # the newest job wins
    items = [
        {
            "id": d.id,
            "shipment_id": d.shipment_id,
            "shipment_name": name,
            "original_filename": d.original_filename,
            "detected_type": d.detected_type.value,
            "doc_type": d.doc_type.value if d.doc_type else None,
            "status": d.status.value,
            "failure_reason": d.failure_reason,
            "pause_reason": pause.get(d.id) if d.status == DocumentStatus.paused else None,
            "page_count": d.page_count,
            "fields_uncertain": int(uncertain.get(d.id, 0)),
            "pages_failed": int(failed_pages.get(d.id, 0)),
            "created_at": d.created_at,
        }
        for d, name in rows
    ]
    return {
        "items": items,
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "by_status": dict(sorted(by_status.items())),
        "by_type": dict(sorted(by_type.items())),
    }


# --- Review queue (AC-99) ----------------------------------------------------------------


def _queue_items(session: Session) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    excs = list(
        session.scalars(
            select(ShipmentException).where(
                ShipmentException.status.in_(ACTIVE),
                ShipmentException.source_type.in_(
                    (
                        ExceptionSourceType.page_extraction_failure,
                        ExceptionSourceType.field_proposal,
                        ExceptionSourceType.reconciliation_result,
                    )
                ),
            )
        )
    )
    # A reconciliation exception's source key is "<document A>:<document B>:<field>" (the
    # natural key, ADR 0025); only those whose current result is Needs review are queued.
    rec_shipments = {
        e.shipment_id for e in excs if e.source_type == ExceptionSourceType.reconciliation_result
    }
    recs = (
        {
            f"{r.document_a_id}:{r.document_b_id}:{r.canonical_field}": r
            for r in session.scalars(
                select(ReconciliationResult).where(
                    ReconciliationResult.shipment_id.in_(rec_shipments),
                    ReconciliationResult.pipeline_version == PIPELINE_VERSION,
                    ReconciliationResult.status == ReconciliationStatus.needs_review,
                )
            )
        }
        if rec_shipments
        else {}
    )

    def proposal_field(e: ShipmentException) -> str:
        # source_id is the natural key "proposal:<human-confirmed field id>".
        return e.source_id.removeprefix("proposal:")

    field_ids = {
        proposal_field(e) for e in excs if e.source_type == ExceptionSourceType.field_proposal
    }
    for r in recs.values():
        field_ids |= {i for i in (r.field_a_id, r.field_b_id) if i}
    fields = (
        {
            f.id: f
            for f in session.scalars(select(ExtractedField).where(ExtractedField.id.in_(field_ids)))
        }
        if field_ids
        else {}
    )
    for e in excs:
        base = {
            "exception_id": e.id,
            "shipment_id": e.shipment_id,
            "severity": e.severity.value,
            "exception_status": e.status.value,
            "created_at": e.created_at,
        }
        if e.source_type == ExceptionSourceType.page_extraction_failure:
            page = int(e.source_id.rsplit(":p", 1)[1]) if ":p" in e.source_id else None
            items.append(
                {
                    **base,
                    "kind": "failed_page",
                    "document_id": e.document_id,
                    "page": page,
                    "field_id": None,
                    "field_path": None,
                    "reason": e.explanation,
                }
            )
        elif e.source_type == ExceptionSourceType.field_proposal:
            human = fields.get(proposal_field(e))
            items.append(
                {
                    **base,
                    "kind": "proposal",
                    "document_id": e.document_id,
                    "page": human.page_number if human else None,
                    "field_id": proposal_field(e),
                    "field_path": human.field_path if human else None,
                    "reason": e.title,
                }
            )
        else:
            rec = recs.get(e.source_id)
            if rec is None:  # mismatch or missing value: triaged on the Exceptions screen
                continue
            # Open the side whose value is uncertain (the reason the comparison failed).
            side = next(
                (
                    fields[i]
                    for i in (rec.field_a_id, rec.field_b_id)
                    if i and i in fields and fields[i].uncertain
                ),
                fields.get(rec.field_a_id or "") or fields.get(rec.field_b_id or ""),
            )
            items.append(
                {
                    **base,
                    "kind": "needs_review",
                    "document_id": side.document_id if side else rec.document_a_id,
                    "page": side.page_number if side else None,
                    "field_id": side.id if side else None,
                    "field_path": rec.canonical_field,
                    "reason": rec.explanation,
                }
            )
    for f in session.scalars(
        select(ExtractedField).where(
            ExtractedField.kind == FieldKind.extracted,
            ExtractedField.pipeline_version == PIPELINE_VERSION,
            ExtractedField.uncertain.is_(True),
            ExtractedField.review_status == ReviewStatus.unreviewed,
        )
    ):
        items.append(
            {
                "exception_id": None,
                "shipment_id": None,  # filled from the document below
                "severity": None,
                "exception_status": None,
                "created_at": f.created_at,
                "kind": "uncertain_field",
                "document_id": f.document_id,
                "page": f.page_number,
                "field_id": f.id,
                "field_path": f.field_path,
                "reason": f.uncertain_reason,
            }
        )
    return items


def review_queue(
    session: Session, kinds: list[str], shipment_id: str | None, limit: int, offset: int
) -> dict[str, Any]:
    """Everything that needs a person, across shipments, most urgent first: by kind
    (QUEUE_KINDS order), then severity, then shipment, document, page and field. Counts per
    kind are taken before the kind filter (the sidebar shows the total)."""
    if shipment_id is not None:
        get_shipment_model(session, shipment_id)
    items = _queue_items(session)
    doc_ids = {i["document_id"] for i in items if i["document_id"]}
    docs = (
        {d.id: d for d in session.scalars(select(Document).where(Document.id.in_(doc_ids)))}
        if doc_ids
        else {}
    )
    for i in items:
        doc = docs.get(i["document_id"] or "")
        if i["shipment_id"] is None and doc is not None:
            i["shipment_id"] = doc.shipment_id
        i["document_name"] = doc.original_filename if doc else None
    items = [i for i in items if i["shipment_id"] is not None]
    if shipment_id is not None:
        items = [i for i in items if i["shipment_id"] == shipment_id]
    shipments, _ = _names(session, {i["shipment_id"] for i in items}, set())
    for i in items:
        i["shipment_name"] = shipments.get(i["shipment_id"])
        i["id"] = f"{i['kind']}:{i['exception_id'] or i['field_id']}"
    counts = Counter(i["kind"] for i in items)
    if kinds:
        items = [i for i in items if i["kind"] in kinds]
    items.sort(
        key=lambda i: (
            QUEUE_KINDS.index(i["kind"]),
            SEVERITY_RANK.get(i["severity"] or "", 9),
            i["shipment_name"] or "",
            i["document_name"] or "",
            i["page"] or 0,
            i["field_path"] or "",
            i["id"],
        )
    )
    return {
        "items": items[offset : offset + limit],
        "total": len(items),
        "limit": limit,
        "offset": offset,
        "counts": {k: int(counts.get(k, 0)) for k in QUEUE_KINDS},
        "counts_total": int(sum(counts.values())),
    }
