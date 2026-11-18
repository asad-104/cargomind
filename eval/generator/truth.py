"""Ground-truth discrepancy keys (pre-registration §3), computed from the generator's typed
values with the generator's own arithmetic — never by running pipeline code.

Which fields are compared on which document types is part of the matching rule's
definition, so it is read from the frozen reconciliation field map (ADR 0011); the
comparisons themselves are reimplemented here.

truth-v2 (after dev pass 1, B1; pre-registration "Changes since dev pass 1"): a Missing
value key exists only when the field is absent from a document whose type requires it
(the frozen required-fields map, REQUIRED_FIELDS). Absence of a field that is not required
on that document type is not a discrepancy. truth-v1 listed every pair with exactly one
value missing.

Key: (discrepancy_type, canonical_field, sorted document IDs); the bundle ID is added by
the caller. Types: line_arithmetic, invoice_total, net_exceeds_gross,
container_check_digit, mismatch, missing_value.
"""

from __future__ import annotations

from decimal import Decimal
from itertools import combinations
from typing import Any

from cargomind.pipeline.reconciliation import FIELD_MAP, REQUIRED_FIELDS
from cargomind.pipeline.types import DocType
from eval.generator.values import DocValues, container_valid, printed_weight

WEIGHT_TOLERANCE = Decimal("0.005")  # relative, reconciliation (frozen tolerance)
LINE_TOLERANCE = Decimal("0.01")
TOTAL_TOLERANCE_PER_LINE = Decimal("0.01")

Key = tuple[str, str, tuple[str, ...]]


def comparable(doc: DocValues, name: str) -> Any:
    """The typed value of a FIELD_MAP field on a document, or None if not printed."""
    if name in {"gross_weight", "net_weight"}:
        kg = doc.gross_kg if name == "gross_weight" else doc.net_kg
        return None if kg is None else printed_weight(kg, doc.style)[1]
    if name == "package_count":
        return doc.package_count
    if name == "total_quantity":
        return doc.total_quantity
    if name == "currency":
        return doc.currency
    if name == "container_numbers":
        return frozenset(doc.containers) if doc.containers else None
    if name in {"shipper", "consignee"}:
        p = doc.parties.get(name)
        return None if p is None else p.key
    if name in {"origin", "destination"}:
        place = doc.places.get(name)
        return None if place is None else place.key
    return doc.refs.get(name)


def _differs(name: str, a: Any, b: Any) -> bool:
    if name in {"gross_weight", "net_weight"}:
        base = max(abs(a), abs(b))
        return bool(base) and abs(a - b) / base > WEIGHT_TOLERANCE
    return bool(a != b)


def _show(value: Any) -> str:
    """Stable text (sets sorted, so output never depends on the hash seed)."""
    return ", ".join(sorted(value)) if isinstance(value, frozenset) else str(value)


def discrepancies(docs: list[DocValues]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    def add(kind: str, name: str, ids: list[str], detail: str) -> None:
        out.append({"type": kind, "field": name, "documents": sorted(ids), "detail": detail})

    # Cross-document (reconciliation owns these).
    for a, b in combinations(docs, 2):
        for name, spec in FIELD_MAP.items():
            types = {t.value for t in spec.doc_types}
            if a.doc_type not in types or b.doc_type not in types:
                continue
            va, vb = comparable(a, name), comparable(b, name)
            if va is None and vb is None:
                continue
            if (va is None) != (vb is None):
                missing = a if va is None else b
                if name in REQUIRED_FIELDS[DocType(missing.doc_type)]:
                    add(
                        "missing_value",
                        name,
                        [a.doc_id, b.doc_id],
                        f"absent from {missing.doc_id} ({missing.doc_type}), where it is required",
                    )
            elif _differs(name, va, vb):
                add("mismatch", name, [a.doc_id, b.doc_id], f"{_show(va)} vs {_show(vb)}")

    # Within-document (validation owns these).
    for d in docs:
        if d.doc_type == "commercial_invoice" and d.lines:
            bad = [
                i
                for i, ln in enumerate(d.lines)
                if ln.unit_price is not None
                and ln.line_total is not None
                and abs(ln.quantity * ln.unit_price - ln.line_total) > LINE_TOLERANCE
            ]
            if bad:
                add("line_arithmetic", "line_items", [d.doc_id], f"lines {bad}")
            if d.amount is not None:
                line_sum = sum((ln.line_total or Decimal(0) for ln in d.lines), Decimal(0))
                tol = TOTAL_TOLERANCE_PER_LINE * len(d.lines)
                if abs(line_sum - d.amount) > tol:
                    add("invoice_total", "invoice_total", [d.doc_id], f"{line_sum} vs {d.amount}")
        g, n = comparable(d, "gross_weight"), comparable(d, "net_weight")
        if g is not None and n is not None and n > g:
            add("net_exceeds_gross", "net_weight", [d.doc_id], f"net {n} > gross {g}")
        if d.containers and any(not container_valid(c) for c in d.containers):
            bad_c = [c for c in d.containers if not container_valid(c)]
            add("container_check_digit", "container_numbers", [d.doc_id], ", ".join(bad_c))
    return out


def key_of(item: dict[str, Any]) -> Key:
    return (item["type"], item["field"], tuple(item["documents"]))
