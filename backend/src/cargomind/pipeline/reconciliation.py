"""Cross-document reconciliation (ADR 0011, spec AC-32 to AC-34).

Reconciliation owns every cross-document equality check. Only fields listed
in FIELD_MAP are compared, and only between documents whose type carries the
field. Each document pair and field yields at most one result with exactly
one status:

- Match: equal after normalization, within tolerance
- Mismatch: both present and different beyond tolerance (both values kept)
- Missing value: present on one document and absent on the other, where the other
  document's pages were all read and the field is required for its document type
  (REQUIRED_FIELDS, frozen with the pre-registration)
- Not comparable: no defined comparison (e.g. quantity units differ), or the field is
  absent from a document with a failed page (the value may be on that page; the
  page-extraction-failure exception owns it)
- Needs review: at least one value is uncertain (unless human-confirmed)

Pairs where neither document has the field produce no result, and neither does an
absence of a field that is not required on that document type. Parties are compared
on their name only (`shipper.name`, `consignee.name`; the address is not reconciled).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations

from cargomind.pipeline.normalization import number_of
from cargomind.pipeline.types import DocType, DocumentView, FieldRecord, RecStatus
from cargomind.pipeline.view import list_values, scalar

RULES_VERSION = "rec-rules-v2"

#: Field paths read for a reconciliation field when they differ from its name (schema-v2:
#: parties are split into name and address, and only the name is reconciled).
READ_PATHS: dict[str, str] = {"shipper": "shipper.name", "consignee": "consignee.name"}

CI, PL, BL, PO, DI, SC = (
    DocType.commercial_invoice,
    DocType.packing_list,
    DocType.bill_of_lading,
    DocType.purchase_order,
    DocType.delivery_instruction,
    DocType.supporting_certificate,
)


@dataclass(frozen=True)
class ReconciliationConfig:
    weight_relative_tolerance: Decimal = Decimal("0.005")


@dataclass(frozen=True)
class FieldSpec:
    comparison: str  # weight | exact_number | quantity | exact | set
    doc_types: frozenset[DocType]


#: Frozen with the evaluation pre-registration. Origin/destination = loading/discharge.
FIELD_MAP: dict[str, FieldSpec] = {
    "gross_weight": FieldSpec("weight", frozenset({CI, PL, BL})),
    "net_weight": FieldSpec("weight", frozenset({CI, PL, BL})),
    "package_count": FieldSpec("exact_number", frozenset({CI, PL, BL, DI})),
    "total_quantity": FieldSpec("quantity", frozenset({CI, PL, PO})),
    "currency": FieldSpec("exact", frozenset({CI, PO})),
    "container_numbers": FieldSpec("set", frozenset({CI, PL, BL, DI})),
    "po_number": FieldSpec("exact", frozenset({CI, PL, BL, PO, DI, SC})),
    "invoice_number": FieldSpec("exact", frozenset({CI, PL})),
    "shipper": FieldSpec("exact", frozenset({CI, PL, BL, PO, SC})),
    "consignee": FieldSpec("exact", frozenset({CI, PL, BL, PO, DI, SC})),
    "origin": FieldSpec("exact", frozenset({CI, PL, BL, SC})),
    "destination": FieldSpec("exact", frozenset({CI, PL, BL, DI, SC})),
}

#: Fields whose absence on a document of this type is a Medium (not Low) finding (ADR 0012).
#: Frozen with the evaluation pre-registration.
REQUIRED_FIELDS: dict[DocType, frozenset[str]] = {
    CI: frozenset({"invoice_number", "currency", "shipper", "consignee"}),
    PL: frozenset({"package_count", "gross_weight"}),
    BL: frozenset({"shipper", "consignee", "origin", "destination", "container_numbers"}),
    PO: frozenset({"po_number", "currency"}),
    DI: frozenset({"consignee"}),
    SC: frozenset(),
}


@dataclass(frozen=True)
class Comparison:
    field: str
    document_a_id: str
    document_b_id: str
    record_a: FieldRecord | None
    record_b: FieldRecord | None
    value_a: str | None
    value_b: str | None
    status: RecStatus
    explanation: str
    required_missing: bool = False


@dataclass(frozen=True)
class _Side:
    record: FieldRecord | None
    value: str | None  # display value (raw)
    canonical: str | None
    present: bool
    uncertain: bool
    reason: str | None


def _scalar_side(view: DocumentView, name: str) -> _Side:
    record = scalar(view, READ_PATHS.get(name, name)).record
    if record is None:
        return _Side(None, None, None, False, False, None)
    uncertain = record.uncertain and not record.human
    return _Side(record, record.raw, record.canonical, True, uncertain, record.reason)


def _set_side(view: DocumentView, name: str) -> _Side:
    records = list_values(view, name)
    if not records:
        return _Side(None, None, None, False, False, None)
    uncertain = any(r.uncertain and not r.human for r in records)
    canon = sorted(r.canonical or f"?{r.raw}" for r in records)
    raws = ", ".join(r.raw or "" for r in records)
    reason = next((r.reason for r in records if r.uncertain), None)
    return _Side(records[0], raws, "|".join(canon), True, uncertain, reason)


def _compare_values(
    spec: FieldSpec, a: _Side, b: _Side, cfg: ReconciliationConfig
) -> tuple[RecStatus, str]:
    if spec.comparison == "weight":
        na, nb = number_of(a.canonical), number_of(b.canonical)
        if na is None or nb is None:
            return RecStatus.not_comparable, "weight could not be read as a number"
        base = max(abs(na), abs(nb))
        rel = (abs(na - nb) / base) if base else Decimal(0)
        ok = rel <= cfg.weight_relative_tolerance
        return (
            RecStatus.match if ok else RecStatus.mismatch,
            f"{na} kg vs {nb} kg; relative difference {rel:.4%} "
            f"(tolerance {cfg.weight_relative_tolerance:.2%})",
        )
    if spec.comparison == "quantity":
        unit_a = a.canonical.split(" ", 1)[1] if a.canonical and " " in a.canonical else None
        unit_b = b.canonical.split(" ", 1)[1] if b.canonical and " " in b.canonical else None
        if unit_a and unit_b and unit_a != unit_b:
            return RecStatus.not_comparable, f"units differ ({unit_a} vs {unit_b}); no conversion"
        na, nb = number_of(a.canonical), number_of(b.canonical)
        if na is None or nb is None:
            return RecStatus.not_comparable, "quantity could not be read as a number"
        return (RecStatus.match if na == nb else RecStatus.mismatch), f"{na} vs {nb}"
    if spec.comparison == "exact_number":
        na, nb = number_of(a.canonical), number_of(b.canonical)
        if na is None or nb is None:
            return RecStatus.not_comparable, "value could not be read as a number"
        return (RecStatus.match if na == nb else RecStatus.mismatch), f"{na} vs {nb}"
    same = a.canonical == b.canonical
    return (
        RecStatus.match if same else RecStatus.mismatch,
        "equal after normalization" if same else "different after normalization",
    )


def compare_pair(
    name: str, a: DocumentView, b: DocumentView, cfg: ReconciliationConfig
) -> Comparison | None:
    spec = FIELD_MAP[name]
    side: Callable[[DocumentView, str], _Side] = (
        _set_side if spec.comparison == "set" else _scalar_side
    )
    sa, sb = side(a, name), side(b, name)
    if a.document_id > b.document_id:
        a, b, sa, sb = b, a, sb, sa
    if not sa.present and not sb.present:
        return None

    def result(status: RecStatus, explanation: str, required: bool = False) -> Comparison:
        return Comparison(
            name,
            a.document_id,
            b.document_id,
            sa.record,
            sb.record,
            sa.value,
            sb.value,
            status,
            explanation,
            required,
        )

    if sa.present != sb.present:
        missing_view, present_view = (a, b) if not sa.present else (b, a)
        if missing_view.failed_pages:
            pages = ", ".join(str(p) for p in sorted(missing_view.failed_pages))
            return result(
                RecStatus.not_comparable,
                f"{name} cannot be compared: extraction failed on page {pages} of document "
                f"{missing_view.document_id}",
            )
        if name not in REQUIRED_FIELDS.get(missing_view.doc_type, frozenset()):
            return None  # absence of a field that is not required is not a discrepancy
        return result(
            RecStatus.missing_value,
            f"{name} is on document {present_view.document_id} but not on document "
            f"{missing_view.document_id}, where it is required",
            True,
        )
    if sa.uncertain or sb.uncertain:
        reasons = "; ".join(r for r in (sa.reason, sb.reason) if r) or "uncertain value"
        return result(RecStatus.needs_review, f"cannot compare reliably: {reasons}")
    status, explanation = _compare_values(spec, sa, sb, cfg)
    return result(status, explanation)


def reconcile(views: list[DocumentView], cfg: ReconciliationConfig) -> list[Comparison]:
    """All mapped comparisons across the shipment's documents."""
    out: list[Comparison] = []
    ordered = sorted(views, key=lambda v: v.document_id)
    for a, b in combinations(ordered, 2):
        for name, spec in FIELD_MAP.items():
            if a.doc_type in spec.doc_types and b.doc_type in spec.doc_types:
                comparison = compare_pair(name, a, b, cfg)
                if comparison is not None:
                    out.append(comparison)
    return out
