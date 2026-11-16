"""Typed synthetic values and their printed forms. Independent of the CargoMind pipeline:
ground truth is computed from these typed values, never from pipeline code."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

KG_PER_LB = Decimal("0.45359237")
Convention = Literal["dot", "comma"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def iso6346_check_digit(first_ten: str) -> int:
    """ISO 6346 check digit (own implementation, used to build ground truth)."""
    values: dict[str, int] = {}
    n = 10
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        if n % 11 == 0:
            n += 1
        values[letter] = n
        n += 1
    total = sum((values[c] if c.isalpha() else int(c)) << i for i, c in enumerate(first_ten))
    return total % 11 % 10


def container_valid(number: str) -> bool:
    return int(number[10]) == iso6346_check_digit(number[:10])


@dataclass(frozen=True)
class Party:
    key: str  # identity used by ground truth
    name: str
    address: tuple[str, str]


@dataclass(frozen=True)
class Place:
    key: str
    name: str


@dataclass
class Style:
    """How one document prints its values (format variation lives here)."""

    convention: Convention = "dot"
    grouping: bool = True
    date_format: str = "iso"  # iso | dmy_dot | dmy_slash | d_mon_y | mon_d_y
    weight_unit: Literal["kg", "lb"] = "kg"
    qty_unit: str = ""  # "" or "pcs"
    party_case: Literal["as_is", "upper"] = "as_is"
    party_trailing_dot: bool = False
    container_format: Literal["plain", "space", "dash"] = "plain"
    currency_symbol: bool = False  # PO only: "€" / "£" / "US$" instead of the code


@dataclass
class Line:
    description: str
    quantity: int
    unit_price: Decimal | None = None
    line_total: Decimal | None = None
    packages: int | None = None
    gross: Decimal | None = None  # kg (PL lines)
    net: Decimal | None = None


@dataclass
class DocValues:
    """What one document prints. A field set to None is not printed (absent)."""

    doc_id: str
    doc_type: str  # pipeline DocType value
    refs: dict[str, str | None] = field(default_factory=dict)
    parties: dict[str, Party | None] = field(default_factory=dict)
    places: dict[str, Place | None] = field(default_factory=dict)
    currency: str | None = None
    amount: Decimal | None = None  # invoice_total (CI) or total_amount (PO)
    total_quantity: int | None = None
    package_count: int | None = None
    gross_kg: Decimal | None = None  # exact kilograms of the printed value
    net_kg: Decimal | None = None
    containers: list[str] | None = None  # canonical; None = not printed
    doc_date: date | None = None
    lines: list[Line] = field(default_factory=list)
    style: Style = field(default_factory=Style)
    scanned: bool = False


def _group(int_part: str, sep: str) -> str:
    out: list[str] = []
    while len(int_part) > 3:
        out.insert(0, int_part[-3:])
        int_part = int_part[:-3]
    out.insert(0, int_part)
    return sep.join(out)


def fmt_number(value: Decimal, decimals: int, style: Style) -> str:
    q = value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    sign = "-" if q < 0 else ""
    text = f"{abs(q):f}"
    int_part, _, frac = text.partition(".")
    thousands, dec = (",", ".") if style.convention == "dot" else (".", ",")
    grouped = _group(int_part, thousands) if style.grouping else int_part
    return sign + grouped + (dec + frac if decimals else "")


def fmt_int(value: int, style: Style) -> str:
    return fmt_number(Decimal(value), 0, style)


def fmt_money(value: Decimal, style: Style) -> str:
    return fmt_number(value, 2, style)


def printed_weight(kg: Decimal, style: Style) -> tuple[str, Decimal]:
    """Printed weight text and the exact kilograms it denotes."""
    if style.weight_unit == "lb":
        lb = (kg / KG_PER_LB).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        return f"{fmt_number(lb, 1, style)} lb", lb * KG_PER_LB
    kg1 = kg.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{fmt_number(kg1, 1, style)} kg", kg1


def fmt_qty(value: int, style: Style) -> str:
    return fmt_int(value, style) + (f" {style.qty_unit}" if style.qty_unit else "")


def fmt_date(d: date, style: Style) -> str:
    match style.date_format:
        case "dmy_dot":
            return f"{d.day:02d}.{d.month:02d}.{d.year}"
        case "dmy_slash":
            return f"{d.day:02d}/{d.month:02d}/{d.year}"
        case "d_mon_y":
            return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
        case "mon_d_y":
            return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"
        case _:
            return d.isoformat()


def fmt_party(p: Party, style: Style) -> str:
    name = p.name.upper() if style.party_case == "upper" else p.name
    return name + "." if style.party_trailing_dot and not name.endswith(".") else name


def fmt_container(c: str, style: Style) -> str:
    match style.container_format:
        case "space":
            return f"{c[:4]} {c[4:10]} {c[10]}"
        case "dash":
            return f"{c[:4]}-{c[4:10]}-{c[10]}"
        case _:
            return c


CURRENCY_SYMBOLS = {"EUR": "€", "GBP": "£", "USD": "US$"}


def fmt_currency(code: str, style: Style) -> str:
    return CURRENCY_SYMBOLS.get(code, code) if style.currency_symbol else code
