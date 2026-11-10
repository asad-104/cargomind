"""Field views with value kinds (spec §4 "Value kinds", AC-74), and result listings.

Precedence (first match wins):
1. human_confirmed: review status confirmed or corrected
2. uncertain: the field is marked uncertain
3. validated: excerpt verified, at least one validation rule or reconciliation result
   involves the field, and every one passed or matched
4. ai_extracted: everything else
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from cargomind.db.enums import (
    FieldKind,
    ReconciliationStatus,
    ReviewStatus,
    ValidationOutcome,
)
from cargomind.db.models import (
    Document,
    ExtractedField,
    ReconciliationResult,
    ShipmentException,
    ValidationResult,
)
from cargomind.services.errors import NotFoundError
from cargomind.services.shipments import get_shipment_model
from cargomind.services.versions import PIPELINE_VERSION

HUMAN = "human_confirmed"
UNCERTAIN = "uncertain"
VALIDATED = "validated"
AI = "ai_extracted"


def value_kind(field: ExtractedField, rule_results: list[str], rec_statuses: list[str]) -> str:
    """`rule_results`: applicable (not not_applicable) validation results involving the field;
    `rec_statuses`: reconciliation statuses involving the field."""
    if field.review_status != ReviewStatus.unreviewed:
        return HUMAN
    if field.uncertain:
        return UNCERTAIN
    checks = len(rule_results) + len(rec_statuses)
    all_ok = all(r == ValidationOutcome.passed.value for r in rule_results) and all(
        s == ReconciliationStatus.match.value for s in rec_statuses
    )
    if field.excerpt_verified and checks > 0 and all_ok:
        return VALIDATED
    return AI


def _checks_for(
    session: Session, document_ids: list[str]
) -> tuple[dict[str, list[str]], dict[str, list[dict[str, str]]]]:
    rules: dict[str, list[str]] = defaultdict(list)
    for v in session.scalars(
        select(ValidationResult).where(
            ValidationResult.document_id.in_(document_ids),
            ValidationResult.pipeline_version == PIPELINE_VERSION,
        )
    ):
        if v.result == ValidationOutcome.not_applicable:
            continue
        for field_id in v.field_ids:
            rules[field_id].append(v.result.value)
    recs: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in session.scalars(
        select(ReconciliationResult).where(
            ReconciliationResult.pipeline_version == PIPELINE_VERSION,
            or_(
                ReconciliationResult.document_a_id.in_(document_ids),
                ReconciliationResult.document_b_id.in_(document_ids),
            ),
        )
    ):
        entry = {"result_id": r.id, "canonical_field": r.canonical_field, "status": r.status.value}
        for linked_id in (r.field_a_id, r.field_b_id):
            if linked_id:
                recs[linked_id].append(entry)
    return rules, recs


def field_views(session: Session, document_ids: list[str]) -> list[dict[str, Any]]:
    if not document_ids:
        return []
    rows = list(
        session.scalars(
            select(ExtractedField)
            .where(
                ExtractedField.document_id.in_(document_ids),
                ExtractedField.kind == FieldKind.extracted,
            )
            .order_by(
                ExtractedField.document_id, ExtractedField.page_number, ExtractedField.field_path
            )
        )
    )
    proposals = {
        p.proposal_for_id: p.raw_value
        for p in session.scalars(
            select(ExtractedField).where(
                ExtractedField.document_id.in_(document_ids),
                ExtractedField.kind == FieldKind.proposal,
            )
        )
    }
    rules, recs = _checks_for(session, document_ids)
    out = []
    for f in rows:
        rec_entries = recs.get(f.id, [])
        kind = value_kind(f, rules.get(f.id, []), [e["status"] for e in rec_entries])
        out.append(
            {
                "id": f.id,
                "document_id": f.document_id,
                "page_number": f.page_number,
                "field_path": f.field_path,
                "value": f.human_value if f.human_value is not None else f.raw_value,
                "value_kind": kind,
                "raw_value": f.raw_value,
                "normalized_value": f.normalized_value,
                "human_value": f.human_value,
                "uncertain": f.uncertain,
                "uncertain_reason": f.uncertain_reason,
                "null_reason": f.null_reason,
                "source_excerpt": f.source_excerpt,
                "excerpt_verified": f.excerpt_verified,
                "excerpt_match_type": f.excerpt_match_type,
                "value_in_excerpt": f.value_in_excerpt,
                "schema_attempt": f.schema_attempt,
                "validation_status": f.validation_status.value,
                "review_status": f.review_status.value,
                "reviewed_by": f.reviewed_by,
                "reviewed_at": f.reviewed_at,
                "provider": f.provider,
                "model": f.model,
                "model_version": f.model_version,
                "prompt_version": f.prompt_version,
                "pipeline_version": f.pipeline_version,
                "reconciliation": rec_entries,
                "proposal_value": proposals.get(f.id),
            }
        )
    return out


def document_fields(session: Session, document_id: str) -> list[dict[str, Any]]:
    if session.get(Document, document_id) is None:
        raise NotFoundError("Document not found")
    return field_views(session, [document_id])


def get_field(session: Session, field_id: str) -> dict[str, Any]:
    field = session.get(ExtractedField, field_id)
    if field is None or field.kind != FieldKind.extracted:
        raise NotFoundError("Field not found")
    (view,) = [v for v in field_views(session, [field.document_id]) if v["id"] == field_id]
    return view


def exception_dict(e: ShipmentException) -> dict[str, Any]:
    return {
        "id": e.id,
        "shipment_id": e.shipment_id,
        "document_id": e.document_id,
        "source_type": e.source_type.value,
        "source_id": e.source_id,
        "severity": e.severity.value,
        "status": e.status.value,
        "title": e.title,
        "explanation": e.explanation,
        "reviewer": e.reviewer,
        "status_changed_at": e.status_changed_at,
        "resolution_note": e.resolution_note,
        "dismiss_reason": e.dismiss_reason,
        "source_changed": e.source_changed,
        "source_changed_at": e.source_changed_at,
        "created_at": e.created_at,
    }


def shipment_exceptions(session: Session, shipment_id: str) -> list[dict[str, Any]]:
    get_shipment_model(session, shipment_id)
    rows = session.scalars(
        select(ShipmentException)
        .where(ShipmentException.shipment_id == shipment_id)
        .order_by(ShipmentException.created_at, ShipmentException.id)
    )
    return [exception_dict(e) for e in rows]


def shipment_validations(session: Session, shipment_id: str) -> list[dict[str, Any]]:
    get_shipment_model(session, shipment_id)
    rows = session.scalars(
        select(ValidationResult)
        .where(
            ValidationResult.shipment_id == shipment_id,
            ValidationResult.pipeline_version == PIPELINE_VERSION,
        )
        .order_by(
            ValidationResult.document_id, ValidationResult.rule_id, ValidationResult.subject_key
        )
    )
    return [
        {
            "id": v.id,
            "document_id": v.document_id,
            "rule_id": v.rule_id,
            "rule_name": v.rule_name,
            "subject_key": v.subject_key,
            "result": v.result.value,
            "severity": v.severity.value,
            "field_ids": list(v.field_ids),
            "explanation": v.explanation,
            "expected": v.expected,
            "actual": v.actual,
        }
        for v in rows
    ]


def shipment_reconciliation(session: Session, shipment_id: str) -> list[dict[str, Any]]:
    get_shipment_model(session, shipment_id)
    rows = session.scalars(
        select(ReconciliationResult)
        .where(
            ReconciliationResult.shipment_id == shipment_id,
            ReconciliationResult.pipeline_version == PIPELINE_VERSION,
        )
        .order_by(ReconciliationResult.canonical_field, ReconciliationResult.document_a_id)
    )
    return [
        {
            "id": r.id,
            "canonical_field": r.canonical_field,
            "document_a_id": r.document_a_id,
            "document_b_id": r.document_b_id,
            "value_a": r.value_a,
            "value_b": r.value_b,
            "status": r.status.value,
            "explanation": r.explanation,
        }
        for r in rows
    ]
