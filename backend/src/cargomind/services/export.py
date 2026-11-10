"""Shipment export, JSON and CSV (spec AC-45 to AC-47, AC-72, AC-74).

The pydantic models below are the source of the committed JSON Schema
(docs/schemas/export-v1.schema.json, regenerate with
`python -m cargomind.cli export-schema`). Exports include open exceptions and
the shipment's real status; an export never implies approval. Page text is
never exported (only the per-field source excerpts, which are provenance).
"""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from cargomind.db.enums import ExceptionStatus, ShipmentStatus
from cargomind.db.models import Document
from cargomind.services.fields import (
    field_views,
    shipment_exceptions,
    shipment_reconciliation,
    shipment_validations,
)
from cargomind.services.shipments import get_shipment_model

EXPORT_SCHEMA_VERSION = "export-v1"
NOT_APPROVAL = (
    "This export is a data extract. It is not an approval; see 'approval.approved' and the "
    "exception list for the review state at export time."
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExportFieldRec(_Strict):
    result_id: str
    canonical_field: str
    status: str


class ExportField(_Strict):
    id: str
    page_number: int
    field_path: str
    value: str | None
    value_kind: Literal["human_confirmed", "uncertain", "validated", "ai_extracted"]
    raw_value: str | None
    normalized_value: str | None
    human_value: str | None
    uncertain: bool
    uncertain_reason: str | None
    null_reason: str | None
    source_excerpt: str | None
    excerpt_verified: bool | None
    excerpt_match_type: str | None
    value_in_excerpt: bool | None
    schema_attempt: int | None
    validation_status: str
    review_status: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    provider: str
    model: str
    model_version: str
    prompt_version: str
    pipeline_version: str
    reconciliation: list[ExportFieldRec]
    proposal_value: str | None


class ExportDocument(_Strict):
    id: str
    original_filename: str
    detected_type: str
    doc_type: str | None
    classification_method: str | None
    status: str
    failure_reason: str | None
    page_count: int | None
    sha256: str
    fields: list[ExportField]


class ExportValidation(_Strict):
    id: str
    document_id: str
    rule_id: str
    rule_name: str
    subject_key: str
    result: str
    severity: str
    field_ids: list[str]
    explanation: str
    expected: str | None
    actual: str | None


class ExportReconciliation(_Strict):
    id: str
    canonical_field: str
    document_a_id: str
    document_b_id: str
    value_a: str | None
    value_b: str | None
    status: str
    explanation: str


class ExportException(_Strict):
    id: str
    document_id: str | None
    source_type: str
    source_id: str
    severity: str
    status: str
    title: str
    explanation: str
    reviewer: str | None
    status_changed_at: datetime | None
    resolution_note: str | None
    dismiss_reason: str | None
    source_changed: bool
    source_changed_at: datetime | None
    created_at: datetime


class ExportShipment(_Strict):
    id: str
    name: str
    reference: str | None
    status: str


class ExportApproval(_Strict):
    approved: bool
    open_exception_count: int
    statement: str


class ShipmentExport(_Strict):
    export_schema_version: Literal["export-v1"]
    generated_at: datetime
    shipment: ExportShipment
    approval: ExportApproval
    documents: list[ExportDocument]
    validations: list[ExportValidation]
    reconciliation: list[ExportReconciliation]
    exceptions: list[ExportException]


def export_json_schema() -> dict[str, Any]:
    schema = ShipmentExport.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://cargomind.invalid/schemas/export-v1.schema.json"
    return schema


def build_export(session: Session, shipment_id: str) -> ShipmentExport:
    shipment = get_shipment_model(session, shipment_id)
    docs = list(
        session.scalars(
            select(Document)
            .where(Document.shipment_id == shipment_id)
            .order_by(Document.created_at, Document.id)
        )
    )
    views = field_views(session, [d.id for d in docs])
    by_doc: dict[str, list[dict[str, Any]]] = {}
    for view in views:
        by_doc.setdefault(view["document_id"], []).append(view)
    exceptions = shipment_exceptions(session, shipment_id)
    open_count = sum(
        1
        for e in exceptions
        if e["status"] in (ExceptionStatus.open.value, ExceptionStatus.in_review.value)
    )
    return ShipmentExport(
        export_schema_version="export-v1",
        generated_at=datetime.now(UTC),
        shipment=ExportShipment(
            id=shipment.id,
            name=shipment.name,
            reference=shipment.reference,
            status=shipment.status.value,
        ),
        approval=ExportApproval(
            approved=shipment.status == ShipmentStatus.approved,
            open_exception_count=open_count,
            statement=NOT_APPROVAL,
        ),
        documents=[
            ExportDocument(
                id=d.id,
                original_filename=d.original_filename,
                detected_type=d.detected_type.value,
                doc_type=d.doc_type.value if d.doc_type else None,
                classification_method=d.classification_method.value
                if d.classification_method
                else None,
                status=d.status.value,
                failure_reason=d.failure_reason,
                page_count=d.page_count,
                sha256=d.sha256,
                fields=[
                    ExportField(**{k: v for k, v in f.items() if k != "document_id"})
                    for f in by_doc.get(d.id, [])
                ],
            )
            for d in docs
        ],
        validations=[ExportValidation(**v) for v in shipment_validations(session, shipment_id)],
        reconciliation=[
            ExportReconciliation(**r) for r in shipment_reconciliation(session, shipment_id)
        ],
        exceptions=[
            ExportException(**{k: v for k, v in e.items() if k != "shipment_id"})
            for e in exceptions
        ],
    )


def export_json(session: Session, shipment_id: str) -> str:
    return build_export(session, shipment_id).model_dump_json(indent=2)


CSV_COLUMNS = (
    "shipment_id",
    "shipment_status",
    "approved",
    "open_exception_count",
    "document_id",
    "original_filename",
    "doc_type",
    "page_number",
    "field_path",
    "value",
    "value_kind",
    "raw_value",
    "normalized_value",
    "human_value",
    "uncertain",
    "uncertain_reason",
    "source_excerpt",
    "excerpt_verified",
    "validation_status",
    "review_status",
    "reviewed_by",
    "reconciliation_statuses",
    "provider",
    "model",
    "model_version",
    "prompt_version",
    "pipeline_version",
)
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(value: object) -> str:
    """Stringify, escaping values a spreadsheet would run as a formula (AC-46)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def export_csv(session: Session, shipment_id: str) -> str:
    data = build_export(session, shipment_id)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for doc in data.documents:
        for f in doc.fields:
            row: dict[str, object] = {
                "shipment_id": data.shipment.id,
                "shipment_status": data.shipment.status,
                "approved": data.approval.approved,
                "open_exception_count": data.approval.open_exception_count,
                "document_id": doc.id,
                "original_filename": doc.original_filename,
                "doc_type": doc.doc_type,
                "reconciliation_statuses": ";".join(
                    f"{r.canonical_field}={r.status}" for r in f.reconciliation
                ),
                **{
                    k: getattr(f, k)
                    for k in (
                        "page_number",
                        "field_path",
                        "value",
                        "value_kind",
                        "raw_value",
                        "normalized_value",
                        "human_value",
                        "uncertain",
                        "uncertain_reason",
                        "source_excerpt",
                        "excerpt_verified",
                        "validation_status",
                        "review_status",
                        "reviewed_by",
                        "provider",
                        "model",
                        "model_version",
                        "prompt_version",
                        "pipeline_version",
                    )
                },
            }
            writer.writerow([csv_cell(row[c]) for c in CSV_COLUMNS])
    return out.getvalue()


def schema_text() -> str:
    return json.dumps(export_json_schema(), indent=2, sort_keys=True) + "\n"
