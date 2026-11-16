"""Bundle categories (pre-registration §4) and the planting of discrepancies, near-misses
and format variations. Every function is driven by the bundle's seeded RNG."""

from __future__ import annotations

import random
from dataclasses import dataclass
from decimal import Decimal

from cargomind.pipeline.reconciliation import FIELD_MAP
from eval.generator.facts import Facts, container, party
from eval.generator.values import DocValues, printed_weight

CLEAN, NEAR_MISS = "clean", "near_miss"
#: Also the planting order: totals after line arithmetic, and missing values before the
#: changes that need a field on at least two documents.
ERROR_CATEGORIES = (
    "line_arithmetic",
    "invoice_total",
    "missing_value",
    "net_exceeds_gross",
    "cross_doc_qty_weight_pkg",
    "currency",
    "container",
    "reference_party",
)

#: Fields another category in the same bundle relies on; missing_value never drops them.
PROTECTS = {
    "cross_doc_qty_weight_pkg": {"gross_weight", "net_weight", "package_count", "total_quantity"},
    "net_exceeds_gross": {"gross_weight", "net_weight"},
    "currency": {"currency"},
    "container": {"container_numbers"},
    "reference_party": {"po_number", "invoice_number", "shipper", "consignee"},
}
MODIFIERS = ("format_variation", "prompt_injection", "scanned_pages")
CATEGORIES = (CLEAN, *ERROR_CATEGORIES, NEAR_MISS, *MODIFIERS)

#: Which ground-truth key types each error category must produce (checked at build time).
EXPECTED_TYPES: dict[str, set[tuple[str, str | None]]] = {
    "line_arithmetic": {("line_arithmetic", None)},
    "invoice_total": {("invoice_total", None)},
    "cross_doc_qty_weight_pkg": {
        ("mismatch", "gross_weight"),
        ("mismatch", "net_weight"),
        ("mismatch", "package_count"),
        ("mismatch", "total_quantity"),
    },
    "net_exceeds_gross": {("net_exceeds_gross", None)},
    "currency": {("mismatch", "currency")},
    "container": {("container_check_digit", None), ("mismatch", "container_numbers")},
    "missing_value": {("missing_value", None)},
    "reference_party": {
        ("mismatch", "po_number"),
        ("mismatch", "invoice_number"),
        ("mismatch", "shipper"),
        ("mismatch", "consignee"),
    },
}


@dataclass(frozen=True)
class Allocation:
    n: int
    clean: int
    near_miss: int
    per_error: int  # error-category slots per category (2-3 categories per error bundle)
    mods: tuple[int, int, int]  # bundles with format variation, injection, scanned pages


#: Split sizes and allocations (pre-registration §4: 20 dev / 30 held-out, ≈20% clean).
ALLOCATION = {
    "dev": Allocation(20, 4, 3, 4, (6, 3, 4)),
    "heldout": Allocation(30, 6, 4, 6, (9, 4, 6)),
}


def allocate(split: str, rng: random.Random) -> list[list[str]]:
    """Categories per bundle, stratified so every category appears in the split."""
    a = ALLOCATION[split]
    n_error = a.n - a.clean - a.near_miss
    slots = [c for c in ERROR_CATEGORIES for _ in range(a.per_error)]
    rng.shuffle(slots)
    errors: list[list[str]] = [[slots[i]] for i in range(n_error)]
    for extra in slots[n_error:]:
        for b in sorted(range(n_error), key=lambda i: (len(errors[i]), rng.random())):
            if extra not in errors[b]:
                errors[b].append(extra)
                break
    bundles = [[CLEAN] for _ in range(a.clean)] + [[NEAR_MISS] for _ in range(a.near_miss)]
    bundles += errors
    for mod, count in zip(MODIFIERS, a.mods, strict=True):
        for b in rng.sample(range(len(bundles)), count):
            bundles[b].append(mod)
    order = list(range(len(bundles)))
    rng.shuffle(order)
    return [bundles[i] for i in order]


def carriers(docs: list[DocValues], name: str) -> list[DocValues]:
    types = {t.value for t in FIELD_MAP[name].doc_types}
    return [d for d in docs if d.doc_type in types]


def _of(docs: list[DocValues], doc_type: str) -> DocValues:
    return next(d for d in docs if d.doc_type == doc_type)


def _money(rng: random.Random, base: Decimal) -> Decimal:
    """A clearly wrong amount: 3-12% off, or a slip of 100.00-900.00."""
    if rng.random() < 0.5:
        delta = (base * Decimal(rng.randint(3, 12)) / 100).quantize(Decimal("0.01"))
    else:
        delta = Decimal(rng.randint(1, 9) * 100)
    return delta if rng.random() < 0.5 else -min(delta, base / 2).quantize(Decimal("0.01"))


# --- error categories ------------------------------------------------------------------------


def line_arithmetic(docs: list[DocValues], f: Facts, rng: random.Random) -> str:
    ci = _of(docs, "commercial_invoice")
    i = rng.randrange(len(ci.lines))
    line = ci.lines[i]
    assert line.line_total is not None  # noqa: S101
    line.line_total = line.line_total + _money(rng, line.line_total)
    ci.amount = sum((ln.line_total or Decimal(0) for ln in ci.lines), Decimal(0))
    return f"{ci.doc_id}: line {i + 1} total does not equal quantity × unit price"


def invoice_total(docs: list[DocValues], f: Facts, rng: random.Random) -> str:
    ci = _of(docs, "commercial_invoice")
    assert ci.amount is not None  # noqa: S101
    ci.amount = ci.amount + _money(rng, ci.amount)
    return f"{ci.doc_id}: invoice total differs from the sum of line totals"


def _present(docs: list[DocValues], name: str) -> list[DocValues]:
    return [d for d in carriers(docs, name) if _comparable_present(d, name)]


def cross_doc(docs: list[DocValues], f: Facts, rng: random.Random) -> str:
    names = ["gross_weight", "net_weight", "package_count", "total_quantity"]
    name = rng.choice([n for n in names if len(_present(docs, n)) >= 2])
    d = rng.choice(_present(docs, name))
    if name == "gross_weight":
        assert d.gross_kg is not None  # noqa: S101
        d.gross_kg = (d.gross_kg * (1 + Decimal(rng.randint(3, 15)) / 100)).quantize(Decimal("0.1"))
    elif name == "net_weight":
        assert d.net_kg is not None  # noqa: S101
        d.net_kg = (d.net_kg * (1 - Decimal(rng.randint(3, 15)) / 100)).quantize(Decimal("0.1"))
    elif name == "package_count":
        assert d.package_count is not None  # noqa: S101
        d.package_count = _shift(d.package_count, rng.randint(1, 6), rng)
    else:
        assert d.total_quantity is not None  # noqa: S101
        d.total_quantity = _shift(d.total_quantity, rng.randint(5, 60), rng)
    return f"{d.doc_id}: {name} differs from the other documents"


def _shift(value: int, step: int, rng: random.Random) -> int:
    """value ± step, never below 1 and never equal to value."""
    return value - step if rng.random() < 0.5 and value - step >= 1 else value + step


def _comparable_present(d: DocValues, name: str) -> bool:
    from eval.generator.truth import comparable

    return comparable(d, name) is not None


def net_exceeds_gross(docs: list[DocValues], f: Facts, rng: random.Random) -> str:
    changed = []
    for d in docs:
        if d.gross_kg is not None and d.net_kg is not None:
            d.gross_kg, d.net_kg = d.net_kg, d.gross_kg
            changed.append(d.doc_id)
    return f"{', '.join(changed)}: gross and net weights swapped (net > gross)"


def currency(docs: list[DocValues], f: Facts, rng: random.Random) -> str:
    po = _of(docs, "purchase_order")
    assert po.currency is not None  # noqa: S101
    po.currency = rng.choice([c for c in ("USD", "EUR", "GBP") if c != po.currency])
    return f"{po.doc_id}: currency {po.currency} differs from the invoice"


def container_issue(docs: list[DocValues], f: Facts, rng: random.Random) -> str:
    holders = [d for d in docs if d.containers]
    if rng.random() < 0.5 or len(holders) < 2:
        c = rng.choice(f.containers)
        wrong = c[:10] + str((int(c[10]) + rng.randint(1, 9)) % 10)
        for d in holders:
            assert d.containers is not None  # noqa: S101
            d.containers = [wrong if x == c else x for x in d.containers]
        return f"container {wrong}: invalid check digit on every document"
    d = rng.choice(holders)
    assert d.containers is not None  # noqa: S101
    i = rng.randrange(len(d.containers))
    while True:
        new = container(rng)
        if new not in f.containers:
            break
    d.containers[i] = new
    return f"{d.doc_id}: container {new} differs from the other documents"


_MISSING = (
    "gross_weight",
    "net_weight",
    "package_count",
    "total_quantity",
    "po_number",
    "invoice_number",
    "shipper",
    "consignee",
    "origin",
    "destination",
    "container_numbers",
    "currency",
)


def _drop(d: DocValues, name: str) -> None:
    if name == "gross_weight":
        d.gross_kg = None
    elif name == "net_weight":
        d.net_kg = None
    elif name == "package_count":
        d.package_count = None
    elif name == "total_quantity":
        d.total_quantity = None
    elif name == "container_numbers":
        d.containers = None
    elif name == "currency":
        d.currency = None
    elif name in {"shipper", "consignee"}:
        d.parties[name] = None
    elif name in {"origin", "destination"}:
        d.places[name] = None
    else:
        d.refs[name] = None


def missing_value(
    docs: list[DocValues], f: Facts, rng: random.Random, protected: frozenset[str] = frozenset()
) -> str:
    options = []
    for name in _MISSING:
        if name in protected:
            continue
        present = [d for d in carriers(docs, name) if _comparable_present(d, name)]
        if len(present) >= 2:
            options += [(d, name) for d in present]
    d, name = rng.choice(options)
    _drop(d, name)
    return f"{d.doc_id}: {name} not printed"


def reference_party(docs: list[DocValues], f: Facts, rng: random.Random) -> str:
    names = ["po_number", "consignee", "shipper", "invoice_number"]
    choice = rng.choice([n for n in names if len(_present(docs, n)) >= 2])
    d = rng.choice(_present(docs, choice))
    if choice in {"shipper", "consignee"}:
        taken = {f.shipper.name, f.consignee.name, f.notify.name}
        d.parties[choice] = party(rng, taken)
    else:
        old = d.refs[choice]
        assert old is not None  # noqa: S101
        digits = [i for i, ch in enumerate(old) if ch.isdigit()]
        i = rng.choice(digits)
        new_digit = str((int(old[i]) + rng.randint(1, 9)) % 10)
        d.refs[choice] = old[:i] + new_digit + old[i + 1 :]
    return f"{d.doc_id}: {choice} differs from the other documents"


PLANTERS = {
    "line_arithmetic": line_arithmetic,
    "invoice_total": invoice_total,
    "cross_doc_qty_weight_pkg": cross_doc,
    "net_exceeds_gross": net_exceeds_gross,
    "currency": currency,
    "container": container_issue,
    "missing_value": missing_value,
    "reference_party": reference_party,
}


# --- near-miss (must not be flagged) ---------------------------------------------------------


def near_miss(docs: list[DocValues], f: Facts, rng: random.Random) -> list[str]:
    notes = []
    kinds = rng.sample(["weight", "line", "total"], rng.randint(1, 2))
    ci = _of(docs, "commercial_invoice")
    if "weight" in kinds:
        pool = [d for d in docs if d.gross_kg is not None and d.gross_kg >= 400]
        if pool:
            d = rng.choice(pool)
            assert d.gross_kg is not None  # noqa: S101
            before = printed_weight(d.gross_kg, d.style)[1]
            d.gross_kg = (d.gross_kg * (1 + Decimal(rng.choice([-3, -2, 2, 3])) / 1000)).quantize(
                Decimal("0.1")
            )
            after = printed_weight(d.gross_kg, d.style)[1]
            assert abs(after - before) / max(after, before) <= Decimal("0.0035")  # noqa: S101
            notes.append(f"{d.doc_id}: gross weight differs by ≤ 0.35% (within tolerance)")
    if "line" in kinds:
        line = rng.choice(ci.lines)
        assert line.line_total is not None  # noqa: S101
        line.line_total += Decimal("0.01") * rng.choice([-1, 1])
        ci.amount = sum((ln.line_total or Decimal(0) for ln in ci.lines), Decimal(0))
        notes.append(f"{ci.doc_id}: one line total off by 0.01 (within tolerance)")
    if "total" in kinds:
        assert ci.amount is not None  # noqa: S101
        ci.amount += Decimal("0.01") * rng.choice([-1, 1])
        notes.append(f"{ci.doc_id}: invoice total off by 0.01 (within tolerance)")
    return notes


# --- format variation -------------------------------------------------------------------------

VARIATIONS = (
    "number_convention",
    "lb_weights",
    "date_formats",
    "party_case",
    "container_format",
    "spanning",
    "currency_symbol",
    "no_grouping",
)


#: Each split's format-variation bundles cycle through these, so every one of them occurs.
FORCED_CYCLE = ("spanning", "number_convention", "lb_weights", "date_formats", "spanning")


def choose_variations(rng: random.Random, has_po: bool, forced: str) -> list[str]:
    options = [v for v in VARIATIONS if (has_po or v != "currency_symbol") and v != forced]
    return sorted([forced, *rng.sample(options, rng.randint(1, 2))])


def apply_variations(docs: list[DocValues], variations: list[str], rng: random.Random) -> list[str]:
    notes = []
    for v in variations:
        if v == "number_convention":
            pool = [
                d
                for d in docs
                if d.doc_type in {"commercial_invoice", "purchase_order", "packing_list"}
            ]
            for d in rng.sample(pool, rng.randint(1, len(pool))):
                d.style.convention = "comma"
                notes.append(f"{d.doc_id}: 1.234,56 number convention")
        elif v == "lb_weights":
            pool = [
                d for d in docs if d.gross_kg is not None and d.doc_type != "commercial_invoice"
            ]
            if pool:
                d = rng.choice(pool)
                d.style.weight_unit = "lb"
                notes.append(f"{d.doc_id}: weights in lb")
        elif v == "date_formats":
            for d in docs:
                if d.doc_date is not None:
                    d.style.date_format = rng.choice(["dmy_dot", "dmy_slash", "d_mon_y", "mon_d_y"])
                    notes.append(f"{d.doc_id}: date format {d.style.date_format}")
        elif v == "party_case":
            d = rng.choice([d for d in docs if any(d.parties.values())])
            d.style.party_case = "upper"
            d.style.party_trailing_dot = rng.random() < 0.5
            notes.append(f"{d.doc_id}: party names in upper case")
        elif v == "container_format":
            for d in docs:
                if d.containers and rng.random() < 0.6:
                    d.style.container_format = rng.choice(["space", "dash"])
                    notes.append(f"{d.doc_id}: container numbers spaced")
        elif v == "currency_symbol":
            for d in docs:
                if d.doc_type == "purchase_order":
                    d.style.currency_symbol = True
                    notes.append(f"{d.doc_id}: currency symbol")
        elif v == "no_grouping":
            d = rng.choice(docs)
            d.style.grouping = False
            notes.append(f"{d.doc_id}: no thousands separators")
        elif v == "spanning":
            notes.append("line items span pages")
    return notes
