"""Prediction keys (pre-registration §3). Frozen with the pre-registration.

A prediction is a ShipmentException whose source currently holds and is a failed
ValidationResult, or a ReconciliationResult with status Mismatch or Missing value.
Exceptions from Needs review or Not comparable are not predictions. Each source maps to
one key through the fixed table below, so one discrepancy has exactly one owner.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from cargomind.db.enums import ExceptionSourceType, ReconciliationStatus, ValidationOutcome
from cargomind.db.models import ReconciliationResult, ShipmentException, ValidationResult

Key = tuple[str, str, tuple[str, ...]]  # (discrepancy_type, canonical_field, document IDs)

#: Rule-to-key table (frozen): within-document validation rules (ADR 0010).
RULE_TO_KEY: dict[str, tuple[str, str]] = {
    "INV-LINE-001": ("line_arithmetic", "line_items"),
    "INV-TOT-001": ("invoice_total", "invoice_total"),
    "DOC-WGT-001": ("net_exceeds_gross", "net_weight"),
    "CNTR-FMT-001": ("container_check_digit", "container_numbers"),
}
#: Reconciliation statuses that are predictions (ADR 0011); the field is the canonical field.
STATUS_TO_TYPE: dict[ReconciliationStatus, str] = {
    ReconciliationStatus.mismatch: "mismatch",
    ReconciliationStatus.missing_value: "missing_value",
}


def predicted_keys(
    session: Session, shipment_id: str, names: dict[str, str], pipeline_version: str
) -> set[Key]:
    """Keys of the shipment's current exceptions; `names` maps DB document IDs to bundle IDs."""
    keys: set[Key] = set()
    rows = session.scalars(
        select(ShipmentException).where(
            ShipmentException.shipment_id == shipment_id,
            ShipmentException.source_changed.is_(False),
        )
    )
    for exc in rows:
        if exc.source_type == ExceptionSourceType.validation_result:
            doc, rule, subject = exc.source_id.split(":", 2)
            held = session.scalar(
                select(ValidationResult.id).where(
                    ValidationResult.shipment_id == shipment_id,
                    ValidationResult.document_id == doc,
                    ValidationResult.rule_id == rule,
                    ValidationResult.subject_key == subject,
                    ValidationResult.result == ValidationOutcome.failed,
                    ValidationResult.pipeline_version == pipeline_version,
                )
            )
            if held is not None and rule in RULE_TO_KEY:
                kind, field = RULE_TO_KEY[rule]
                keys.add((kind, field, (names[doc],)))
        elif exc.source_type == ExceptionSourceType.reconciliation_result:
            a, b, field = exc.source_id.split(":", 2)
            status = session.scalar(
                select(ReconciliationResult.status).where(
                    ReconciliationResult.shipment_id == shipment_id,
                    ReconciliationResult.document_a_id == a,
                    ReconciliationResult.document_b_id == b,
                    ReconciliationResult.canonical_field == field,
                    ReconciliationResult.pipeline_version == pipeline_version,
                )
            )
            if status in STATUS_TO_TYPE:
                assert status is not None  # noqa: S101
                keys.add((STATUS_TO_TYPE[status], field, tuple(sorted((names[a], names[b])))))
    return keys
