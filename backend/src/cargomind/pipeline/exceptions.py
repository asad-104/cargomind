"""Exception generation with ADR 0012 severities (spec AC-35, AC-36, AC-38, AC-69).

Each spec carries a natural `source_key` that is stable across reprocessing, so
the persistence layer can insert it once (unique on source type + key). This
module never resolves or dismisses anything.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from cargomind.pipeline.normalization import number_of
from cargomind.pipeline.reconciliation import Comparison
from cargomind.pipeline.types import RecStatus, RuleResult, Severity
from cargomind.pipeline.validation import RuleOutcome

WEIGHT_HIGH_THRESHOLD = Decimal("0.05")


@dataclass(frozen=True)
class ExceptionSpec:
    source_type: (
        str  # validation_result | reconciliation_result | field_proposal | page_extraction_failure
    )
    source_key: str
    severity: Severity
    title: str
    explanation: str
    document_id: str | None


def validation_key(o: RuleOutcome) -> str:
    return f"{o.document_id}:{o.rule_id}:{o.subject_key}"[:100]


def reconciliation_key(c: Comparison) -> str:
    return f"{c.document_a_id}:{c.document_b_id}:{c.field}"[:100]


def page_failure_key(document_id: str, page: int) -> str:
    return f"{document_id}:p{page}"


def proposal_key(field_id: str) -> str:
    return f"proposal:{field_id}"


def from_validation(outcomes: list[RuleOutcome]) -> list[ExceptionSpec]:
    return [
        ExceptionSpec(
            "validation_result",
            validation_key(o),
            o.severity,
            f"{o.rule_id}: {o.rule_name}",
            o.explanation,
            o.document_id,
        )
        for o in outcomes
        if o.result == RuleResult.failed
    ]


def reconciliation_severity(c: Comparison) -> Severity:
    """ADR 0012 severity table, reconciliation rows."""
    if c.status == RecStatus.needs_review:
        return Severity.low
    if c.status == RecStatus.missing_value:
        return Severity.medium if c.required_missing else Severity.low
    # Mismatch
    if c.field in {"currency", "container_numbers"}:
        return Severity.critical
    if c.field in {"package_count", "po_number", "invoice_number", "total_quantity"}:
        return Severity.high
    if c.field in {"gross_weight", "net_weight"}:
        a, b = (
            number_of(c.record_a.canonical if c.record_a else None),
            number_of(c.record_b.canonical if c.record_b else None),
        )
        if a is not None and b is not None and max(abs(a), abs(b)) > 0:
            rel = abs(a - b) / max(abs(a), abs(b))
            return Severity.high if rel > WEIGHT_HIGH_THRESHOLD else Severity.medium
        return Severity.medium
    # shipper, consignee, origin, destination
    return Severity.medium


_TITLES = {
    RecStatus.mismatch: "Mismatch",
    RecStatus.missing_value: "Missing value",
    RecStatus.needs_review: "Needs review",
}


def from_reconciliation(comparisons: list[Comparison]) -> list[ExceptionSpec]:
    out = []
    for c in comparisons:
        if c.status not in _TITLES:
            continue
        explanation = f"{c.explanation} (values: {c.value_a!r} vs {c.value_b!r})"
        out.append(
            ExceptionSpec(
                "reconciliation_result",
                reconciliation_key(c),
                reconciliation_severity(c),
                f"{_TITLES[c.status]}: {c.field}",
                explanation,
                None,
            )
        )
    return out


def page_failure(document_id: str, page: int, reason: str) -> ExceptionSpec:
    return ExceptionSpec(
        "page_extraction_failure",
        page_failure_key(document_id, page),
        Severity.medium,
        f"Extraction failed on page {page}",
        reason,
        document_id,
    )


def proposal_conflict(document_id: str, field_id: str, field_path: str) -> ExceptionSpec:
    return ExceptionSpec(
        "field_proposal",
        proposal_key(field_id),
        Severity.low,
        f"AI proposal differs from a human-confirmed value: {field_path}",
        "Reprocessing produced a different AI value; the human-confirmed value was kept.",
        document_id,
    )
