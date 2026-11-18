"""Deterministic within-document validation rules (ADR 0010, spec AC-27 to AC-30).

Validation owns only arithmetic, format and within-document logic. All
cross-document equality checks belong to reconciliation (ADR 0011).
Rules read canonical (normalized) values and never modify raw values. Missing
or unparseable inputs give `not_applicable` with a reason, never `pass`.

A rule that aggregates values from every page of a document (PAGE_AGGREGATE_RULES) gives
`not_applicable` with "page N extraction failed" when a page of the document failed: its
inputs are incomplete, and the page-extraction-failure exception owns the gap (a2, dev
pass 2; the same principle as reconciliation's Not comparable on a failed page, B1).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from cargomind.pipeline.containers import is_valid as container_is_valid
from cargomind.pipeline.normalization import number_of
from cargomind.pipeline.types import DocType, DocumentView, FieldRecord, RuleResult, Severity
from cargomind.pipeline.view import line_items, list_values, scalar

RULES_VERSION = "val-rules-v2"


@dataclass(frozen=True)
class ValidationConfig:
    line_tolerance: Decimal = Decimal("0.01")
    total_tolerance_per_line: Decimal = Decimal("0.01")


@dataclass(frozen=True)
class RuleOutcome:
    document_id: str
    rule_id: str
    rule_name: str
    subject_key: str
    result: RuleResult
    severity: Severity
    field_ids: tuple[str, ...]
    field_paths: tuple[str, ...]
    explanation: str
    expected: str | None = None
    actual: str | None = None


RULES: dict[str, tuple[str, Severity]] = {
    "INV-LINE-001": ("Quantity × unit price equals line total", Severity.medium),
    "INV-TOT-001": ("Sum of line totals equals invoice total", Severity.high),
    "DOC-WGT-001": ("Net weight does not exceed gross weight", Severity.high),
    "CNTR-FMT-001": ("Container number has a valid ISO 6346 check digit", Severity.high),
}


#: Rules whose inputs come from every page of the document (line items may continue on any
#: page). INV-LINE-001 (one line), DOC-WGT-001 (two named fields; absent → not applicable)
#: and CNTR-FMT-001 (one number) read only values that were extracted.
PAGE_AGGREGATE_RULES = frozenset({"INV-TOT-001"})


def _failed_pages_reason(view: DocumentView) -> str | None:
    if not view.failed_pages:
        return None
    return f"page {', '.join(str(p) for p in sorted(view.failed_pages))} extraction failed"


def _outcome(
    view: DocumentView,
    rule_id: str,
    subject: str,
    result: RuleResult,
    records: list[FieldRecord | None],
    explanation: str,
    expected: str | None = None,
    actual: str | None = None,
) -> RuleOutcome:
    name, severity = RULES[rule_id]
    present = [r for r in records if r is not None]
    return RuleOutcome(
        view.document_id,
        rule_id,
        name,
        subject,
        result,
        severity,
        tuple(r.field_id for r in present if r.field_id),
        tuple(r.field_path for r in present),
        explanation,
        expected,
        actual,
    )


def _num(record: FieldRecord | None) -> Decimal | None:
    if record is None or not record.present:
        return None
    return number_of(record.canonical)


def _missing(records: dict[str, FieldRecord | None]) -> list[str]:
    return [name for name, r in records.items() if _num(r) is None]


def check_line_arithmetic(view: DocumentView, cfg: ValidationConfig) -> list[RuleOutcome]:
    outcomes = []
    for index, line in enumerate(line_items(view)):
        parts = {k: line.get(k) for k in ("quantity", "unit_price", "line_total")}
        subject = f"line_items[{index}]"
        missing = _missing(parts)
        if missing:
            outcomes.append(
                _outcome(
                    view,
                    "INV-LINE-001",
                    subject,
                    RuleResult.not_applicable,
                    list(parts.values()),
                    f"missing or unparseable: {', '.join(missing)}",
                )
            )
            continue
        qty, price, total = (_num(parts[k]) for k in ("quantity", "unit_price", "line_total"))
        assert qty is not None  # noqa: S101 - narrowing (checked by _missing)
        assert price is not None  # noqa: S101
        assert total is not None  # noqa: S101
        expected = qty * price
        diff = abs(expected - total)
        ok = diff <= cfg.line_tolerance
        outcomes.append(
            _outcome(
                view,
                "INV-LINE-001",
                subject,
                RuleResult.passed if ok else RuleResult.failed,
                list(parts.values()),
                f"{qty} × {price} = {expected}; line total {total}; difference {diff} "
                f"(tolerance {cfg.line_tolerance})",
                str(expected),
                str(total),
            )
        )
    return outcomes


def check_invoice_total(view: DocumentView, cfg: ValidationConfig) -> list[RuleOutcome]:
    total_rec = scalar(view, "invoice_total").record
    lines = line_items(view)
    totals = [line.get("line_total") for line in lines]
    failed = _failed_pages_reason(view) if "INV-TOT-001" in PAGE_AGGREGATE_RULES else None
    if failed is not None:
        return [
            _outcome(
                view,
                "INV-TOT-001",
                "document",
                RuleResult.not_applicable,
                [total_rec, *totals],
                failed,
            )
        ]
    if total_rec is None or not lines:
        reason = "no invoice total" if total_rec is None else "no line items"
        return [
            _outcome(
                view, "INV-TOT-001", "document", RuleResult.not_applicable, [total_rec], reason
            )
        ]
    if total_rec.uncertain or any(_num(t) is None for t in totals) or _num(total_rec) is None:
        return [
            _outcome(
                view,
                "INV-TOT-001",
                "document",
                RuleResult.not_applicable,
                [total_rec, *totals],
                "invoice total or a line total is missing, unparseable or uncertain",
            )
        ]
    line_sum = sum((_num(t) or Decimal(0) for t in totals), Decimal(0))
    invoice_total = _num(total_rec)
    assert invoice_total is not None  # noqa: S101
    tolerance = cfg.total_tolerance_per_line * len(lines)
    diff = abs(line_sum - invoice_total)
    ok = diff <= tolerance
    return [
        _outcome(
            view,
            "INV-TOT-001",
            "document",
            RuleResult.passed if ok else RuleResult.failed,
            [total_rec, *totals],
            f"sum of {len(lines)} line totals = {line_sum}; invoice total {invoice_total}; "
            f"difference {diff} (tolerance {tolerance} = {cfg.total_tolerance_per_line} × "
            f"{len(lines)} lines)",
            str(line_sum),
            str(invoice_total),
        )
    ]


def check_net_le_gross(view: DocumentView) -> list[RuleOutcome]:
    gross, net = scalar(view, "gross_weight").record, scalar(view, "net_weight").record
    g, n = _num(gross), _num(net)
    if g is None or n is None or (gross and gross.uncertain) or (net and net.uncertain):
        return [
            _outcome(
                view,
                "DOC-WGT-001",
                "document",
                RuleResult.not_applicable,
                [gross, net],
                "gross or net weight missing, unparseable or uncertain",
            )
        ]
    ok = n <= g
    return [
        _outcome(
            view,
            "DOC-WGT-001",
            "document",
            RuleResult.passed if ok else RuleResult.failed,
            [gross, net],
            f"net {n} kg vs gross {g} kg",
            f"net ≤ {g}",
            str(n),
        )
    ]


def check_containers(view: DocumentView) -> list[RuleOutcome]:
    outcomes = []
    for record in list_values(view, "container_numbers"):
        subject = f"container:{record.canonical or record.raw}"
        if record.canonical is None or len(record.canonical) != 11:
            outcomes.append(
                _outcome(
                    view,
                    "CNTR-FMT-001",
                    subject,
                    RuleResult.failed,
                    [record],
                    f"{record.raw!r} is not in ISO 6346 form (4 letters ending U/J/Z, 7 digits)",
                    "AAAU1234567 form",
                    record.raw,
                )
            )
            continue
        ok = container_is_valid(record.canonical)
        outcomes.append(
            _outcome(
                view,
                "CNTR-FMT-001",
                subject,
                RuleResult.passed if ok else RuleResult.failed,
                [record],
                f"check digit of {record.canonical} is {'valid' if ok else 'invalid'}",
            )
        )
    return outcomes


def validate_document(view: DocumentView, cfg: ValidationConfig) -> list[RuleOutcome]:
    outcomes: list[RuleOutcome] = []
    if view.doc_type == DocType.commercial_invoice:
        outcomes += check_line_arithmetic(view, cfg)
        outcomes += check_invoice_total(view, cfg)
    if any(r.field_path in {"gross_weight", "net_weight"} and r.present for r in view.fields):
        outcomes += check_net_le_gross(view)
    outcomes += check_containers(view)
    return outcomes
