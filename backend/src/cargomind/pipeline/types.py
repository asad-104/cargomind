"""Shared value types for the pure pipeline.

String values match the database enums so services can convert by value; the
pipeline itself never imports the database layer (ADR 0002, AC-31).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class DocType(StrEnum):
    commercial_invoice = "commercial_invoice"
    packing_list = "packing_list"
    bill_of_lading = "bill_of_lading"
    purchase_order = "purchase_order"
    delivery_instruction = "delivery_instruction"
    supporting_certificate = "supporting_certificate"
    other_unknown = "other_unknown"


class Severity(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class RuleResult(StrEnum):
    passed = "pass"
    failed = "fail"
    not_applicable = "not_applicable"


class RecStatus(StrEnum):
    match = "match"
    mismatch = "mismatch"
    missing_value = "missing_value"
    not_comparable = "not_comparable"
    needs_review = "needs_review"


@dataclass(frozen=True)
class FieldRecord:
    """One field value as seen by validation and reconciliation.

    `canonical` is the normalized value as a string (see normalization.py for the
    canonical formats). `human` marks a human-confirmed or corrected value, which is
    never treated as uncertain and never replaced by AI output.
    """

    document_id: str
    page: int
    field_path: str
    raw: str | None
    canonical: str | None
    uncertain: bool = False
    reason: str | None = None
    unit: str | None = None
    human: bool = False
    field_id: str | None = None

    @property
    def present(self) -> bool:
        return self.raw is not None and self.raw.strip() != ""


@dataclass
class DocumentView:
    """All field records of one document (any number of pages).

    `failed_pages` are pages whose extraction failed (a page-extraction-failure exception
    and no field rows): a field absent from the document may be on one of them, so it is
    never reported as missing (B1, dev pass 1).
    """

    document_id: str
    doc_type: DocType
    fields: list[FieldRecord] = field(default_factory=list)
    failed_pages: frozenset[int] = frozenset()
