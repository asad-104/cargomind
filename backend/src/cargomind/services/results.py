"""Persistence of pipeline results: fields, validation, reconciliation, exceptions.

- Page fields are written as each page completes (raw value, excerpt, provenance).
- Normalization runs at document finalization, when the document-level number
  and date conventions are known from all of its values.
- A field whose review status is not `unreviewed` is never modified (AC-40, and a
  DB trigger enforces it). A differing new AI value becomes a separate proposal
  row plus a Low exception.
- Validation and reconciliation rows for the current pipeline version are replaced
  on each run; exceptions are keyed by stable natural keys and inserted once (AC-35).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from cargomind.db.enums import (
    DocumentStatus,
    ExceptionSourceType,
    ExceptionStatus,
    FieldKind,
    FieldValidationStatus,
    ReconciliationStatus,
    ReviewStatus,
    Severity,
    ShipmentStatus,
    ValidationOutcome,
)
from cargomind.db.models import (
    Document,
    ExtractedField,
    ReconciliationResult,
    Shipment,
    ShipmentException,
    ValidationResult,
)
from cargomind.db.types import new_id, utcnow
from cargomind.pipeline import exceptions as exc_rules
from cargomind.pipeline import normalization as nz
from cargomind.pipeline.provenance import check_excerpt
from cargomind.pipeline.reconciliation import Comparison, ReconciliationConfig, reconcile
from cargomind.pipeline.schemas import field_kind
from cargomind.pipeline.types import DocType, DocumentView, FieldRecord
from cargomind.pipeline.validation import RuleOutcome, ValidationConfig, validate_document
from cargomind.services import audit

NUMERIC_KINDS = {"money", "quantity", "count", "weight"}


@dataclass(frozen=True)
class FlatValue:
    field_path: str
    value: str | None
    excerpt: str | None


def flatten(page: BaseModel) -> list[FlatValue]:
    """Flatten a validated page model into field paths (line_items[i].x, list[i])."""
    out: list[FlatValue] = []

    def visit(prefix: str, data: Any) -> None:
        if isinstance(data, dict) and set(data) == {"value", "excerpt"}:
            out.append(FlatValue(prefix, data["value"], data["excerpt"]))
        elif isinstance(data, dict):
            for key, val in data.items():
                visit(f"{prefix}.{key}" if prefix else key, val)
        elif isinstance(data, list):
            for i, item in enumerate(data):
                visit(f"{prefix}[{i}]", item)

    visit("", page.model_dump())
    return out


@dataclass(frozen=True)
class Provenance:
    provider: str
    model: str
    model_version: str
    prompt_version: str
    pipeline_version: str
    schema_attempt: int


def page_done(session: Session, document_id: str, page: int, pipeline_version: str) -> bool:
    """A page is done if it has extracted rows or a recorded extraction failure."""
    has_rows = session.scalar(
        select(ExtractedField.id)
        .where(
            ExtractedField.document_id == document_id,
            ExtractedField.page_number == page,
            ExtractedField.pipeline_version == pipeline_version,
            ExtractedField.kind == FieldKind.extracted,
        )
        .limit(1)
    )
    failed = session.scalar(
        select(ShipmentException.id).where(
            ShipmentException.source_type == ExceptionSourceType.page_extraction_failure,
            ShipmentException.source_id == exc_rules.page_failure_key(document_id, page),
        )
    )
    return has_rows is not None or failed is not None


def save_page_fields(
    session: Session,
    document: Document,
    page: int,
    page_text: str,
    values: list[FlatValue],
    prov: Provenance,
) -> int:
    """Insert or update one page's AI fields; returns the number of proposals created."""
    proposals = 0
    for item in values:
        check = check_excerpt(item.value, item.excerpt, page_text)
        existing = session.scalar(
            select(ExtractedField).where(
                ExtractedField.document_id == document.id,
                ExtractedField.page_number == page,
                ExtractedField.field_path == item.field_path,
                ExtractedField.pipeline_version == prov.pipeline_version,
                ExtractedField.kind == FieldKind.extracted,
            )
        )
        attrs: dict[str, Any] = {
            "raw_value": item.value,
            "source_excerpt": item.excerpt,
            "null_reason": "not_on_page" if item.value is None else None,
            "excerpt_verified": check.excerpt_verified if item.value is not None else None,
            "excerpt_match_type": check.match_type,
            "value_in_excerpt": check.value_in_excerpt,
            "schema_attempt": prov.schema_attempt,
            "uncertain": check.uncertain,
            "uncertain_reason": check.reason,
            "provider": prov.provider,
            "model": prov.model,
            "model_version": prov.model_version,
            "prompt_version": prov.prompt_version,
            "pipeline_version": prov.pipeline_version,
        }
        if existing is None:
            session.add(
                ExtractedField(
                    document_id=document.id,
                    page_number=page,
                    field_path=item.field_path,
                    kind=FieldKind.extracted,
                    **attrs,
                )
            )
            continue
        if existing.review_status == ReviewStatus.unreviewed:
            for key, val in attrs.items():
                setattr(existing, key, val)
            continue
        # Human-reviewed: never modified. A differing AI value becomes a proposal.
        human_value = (
            existing.human_value if existing.human_value is not None else (existing.raw_value)
        )
        if item.value != human_value:
            proposal = ExtractedField(
                document_id=document.id,
                page_number=page,
                field_path=item.field_path,
                kind=FieldKind.proposal,
                proposal_for_id=existing.id,
                **attrs,
            )
            stmt = select(ExtractedField).where(
                ExtractedField.proposal_for_id == existing.id,
                ExtractedField.pipeline_version == prov.pipeline_version,
            )
            prior = session.scalar(stmt)
            if prior is None:
                session.add(proposal)
            else:
                for key, val in attrs.items():
                    setattr(prior, key, val)
            spec = exc_rules.proposal_conflict(document.id, existing.id, item.field_path)
            create_exceptions(session, document.shipment_id, [spec])
            proposals += 1
    session.flush()
    return proposals


def _field_record(row: ExtractedField) -> FieldRecord:
    human = row.review_status != ReviewStatus.unreviewed
    canonical = row.normalized_value
    if human and row.human_value is not None:
        canonical = nz.normalize(
            field_kind(row.field_path), row.human_value, nz.DocContext()
        ).canonical
    return FieldRecord(
        document_id=row.document_id,
        page=row.page_number,
        field_path=row.field_path,
        raw=row.human_value if (human and row.human_value is not None) else row.raw_value,
        canonical=canonical,
        uncertain=False if human else row.uncertain,
        reason=None if human else row.uncertain_reason,
        human=human,
        field_id=row.id,
    )


def normalize_document(session: Session, document: Document, pipeline_version: str) -> None:
    """Normalize all unreviewed fields with document-level conventions."""
    rows = list(
        session.scalars(
            select(ExtractedField).where(
                ExtractedField.document_id == document.id,
                ExtractedField.pipeline_version == pipeline_version,
                ExtractedField.kind == FieldKind.extracted,
            )
        )
    )
    numeric_raws = [
        r.raw_value for r in rows if r.raw_value and field_kind(r.field_path) in NUMERIC_KINDS
    ]
    date_raws = [r.raw_value for r in rows if r.raw_value and field_kind(r.field_path) == "date"]
    ctx = nz.DocContext(
        nz.infer_number_convention(numeric_raws), nz.infer_date_convention(date_raws)
    )
    for row in rows:
        if row.review_status != ReviewStatus.unreviewed:
            continue
        result = nz.normalize(field_kind(row.field_path), row.raw_value, ctx)
        row.normalized_value = result.canonical
        provenance_uncertain = bool(
            row.uncertain
            and row.uncertain_reason
            and not row.uncertain_reason.startswith("normalization:")
        )
        if result.uncertain:
            row.uncertain = True
            reason = (
                row.uncertain_reason
                if provenance_uncertain and row.uncertain_reason
                else f"normalization: {result.reason}"
            )
            row.uncertain_reason = reason[:300]
        elif not provenance_uncertain:
            row.uncertain = False
            row.uncertain_reason = None
    session.flush()


def document_view(session: Session, document: Document, pipeline_version: str) -> DocumentView:
    rows = session.scalars(
        select(ExtractedField).where(
            ExtractedField.document_id == document.id,
            ExtractedField.pipeline_version == pipeline_version,
            ExtractedField.kind == FieldKind.extracted,
        )
    )
    doc_type = DocType(document.doc_type.value) if document.doc_type else DocType.other_unknown
    return DocumentView(document.id, doc_type, [_field_record(r) for r in rows])


def save_validation(
    session: Session, document: Document, outcomes: list[RuleOutcome], pipeline_version: str
) -> None:
    session.execute(
        delete(ValidationResult).where(
            ValidationResult.document_id == document.id,
            ValidationResult.pipeline_version == pipeline_version,
        )
    )
    by_field: dict[str, FieldValidationStatus] = {}
    for o in outcomes:
        session.add(
            ValidationResult(
                shipment_id=document.shipment_id,
                document_id=document.id,
                rule_id=o.rule_id,
                rule_name=o.rule_name,
                subject_key=o.subject_key[:200],
                result=ValidationOutcome(o.result.value),
                severity=Severity(o.severity.value),
                field_ids=list(o.field_ids),
                explanation=o.explanation,
                expected=o.expected,
                actual=o.actual,
                pipeline_version=pipeline_version,
            )
        )
        status = {
            "pass": FieldValidationStatus.passed,
            "fail": FieldValidationStatus.failed,
            "not_applicable": FieldValidationStatus.not_applicable,
        }[o.result.value]
        for field_id in o.field_ids:
            if by_field.get(field_id) != FieldValidationStatus.failed:
                by_field[field_id] = status
    for field_id, status in by_field.items():
        row = session.get(ExtractedField, field_id)
        if row is not None:
            row.validation_status = status
    session.flush()


def save_reconciliation(
    session: Session, shipment_id: str, comparisons: list[Comparison], pipeline_version: str
) -> None:
    session.execute(
        delete(ReconciliationResult).where(
            ReconciliationResult.shipment_id == shipment_id,
            ReconciliationResult.pipeline_version == pipeline_version,
        )
    )
    for c in comparisons:
        session.add(
            ReconciliationResult(
                shipment_id=shipment_id,
                canonical_field=c.field,
                document_a_id=c.document_a_id,
                document_b_id=c.document_b_id,
                field_a_id=c.record_a.field_id if c.record_a else None,
                field_b_id=c.record_b.field_id if c.record_b else None,
                value_a=c.value_a,
                value_b=c.value_b,
                status=ReconciliationStatus(c.status.value),
                explanation=c.explanation,
                pipeline_version=pipeline_version,
            )
        )
    session.flush()


def create_exceptions(
    session: Session, shipment_id: str, specs: list[exc_rules.ExceptionSpec]
) -> int:
    """Insert each spec once (unique on source type + key); never changes existing ones."""
    created = 0
    for spec in specs:
        stmt = (
            sqlite_insert(ShipmentException)
            .values(
                id=new_id(),
                shipment_id=shipment_id,
                document_id=spec.document_id,
                source_type=ExceptionSourceType(spec.source_type),
                source_id=spec.source_key,
                severity=Severity(spec.severity.value),
                status=ExceptionStatus.open,
                title=spec.title[:200],
                explanation=spec.explanation,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            .on_conflict_do_nothing(index_elements=["source_type", "source_id"])
        )
        result = cast(CursorResult[Any], session.execute(stmt))
        if result.rowcount:
            created += 1
            audit.record(
                session,
                "exception_created",
                shipment_id=shipment_id,
                document_id=spec.document_id,
                entity_type="exception",
                entity_id=spec.source_key,
                details={"source_type": spec.source_type, "severity": spec.severity.value},
            )
    return created


def finalize_document(
    session: Session,
    document: Document,
    pipeline_version: str,
    vcfg: ValidationConfig,
    rcfg: ReconciliationConfig,
) -> dict[str, int]:
    """Normalize, validate this document, reconcile the shipment, create exceptions."""
    normalize_document(session, document, pipeline_version)
    view = document_view(session, document, pipeline_version)
    outcomes = validate_document(view, vcfg)
    save_validation(session, document, outcomes, pipeline_version)

    others = session.scalars(
        select(Document).where(
            Document.shipment_id == document.shipment_id,
            Document.id != document.id,
            Document.status == DocumentStatus.processed,
        )
    ).all()
    views = [view] + [document_view(session, d, pipeline_version) for d in others]
    comparisons = reconcile(views, rcfg)
    save_reconciliation(session, document.shipment_id, comparisons, pipeline_version)

    specs = exc_rules.from_validation(outcomes) + exc_rules.from_reconciliation(comparisons)
    created = create_exceptions(session, document.shipment_id, specs)
    shipment = session.get(Shipment, document.shipment_id)
    if shipment is not None:
        open_count = session.scalar(
            select(ShipmentException.id)
            .where(
                ShipmentException.shipment_id == shipment.id,
                ShipmentException.status.in_([ExceptionStatus.open, ExceptionStatus.in_review]),
            )
            .limit(1)
        )
        shipment.status = ShipmentStatus.needs_review if open_count else ShipmentStatus.open
    session.flush()
    return {
        "validation_results": len(outcomes),
        "reconciliation_results": len(comparisons),
        "exceptions_created": created,
    }
