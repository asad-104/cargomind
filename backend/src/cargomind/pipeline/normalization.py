"""Normalization with decimal.Decimal. Raw values are always kept by the caller.

Canonical formats (stored as `normalized_value`):
- money, quantity numbers: plain decimal string, e.g. "1234.56"
- quantity with unit: "1200 PCS"; count: integer string "12"
- weight: kilograms as a decimal string, e.g. "1234.5" (always kg)
- date: ISO "YYYY-MM-DD"; currency: ISO 4217 code; container: "MSCU1234565"
- reference: case-folded, separators removed
- party name: NFKC, punctuation removed, whitespace collapsed, case-folded (no legal-suffix
  rewriting: "Ltd" and "Limited" stay different)
- place: reduced to port and country (the "City, Country" line of a block; text after a
  "Port" / "Port of" word, so street parts before it are dropped), then as a party name

Ambiguous input is never guessed: the result has `canonical=None`, `uncertain=True`
and a reason. Examples: "1.234" or "1,234" with no document-level number
convention; "03/04/2026" with no document-level date convention; "$" without a
country; a weight without a unit.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

NumberConvention = Literal["dot", "comma"]  # decimal separator
DateConvention = Literal["DMY", "MDY"]

KG_PER_LB = Decimal("0.45359237")  # exact by definition


@dataclass(frozen=True)
class Normalized:
    canonical: str | None
    uncertain: bool = False
    reason: str | None = None
    unit: str | None = None


@dataclass(frozen=True)
class DocContext:
    """Document-level conventions inferred from unambiguous values on the document."""

    number_convention: NumberConvention | None = None
    date_convention: DateConvention | None = None


def _uncertain(reason: str) -> Normalized:
    return Normalized(None, True, reason)


def _clean(raw: str) -> str:
    return unicodedata.normalize("NFKC", raw).strip()


# --- Numbers ---

_NUM_TOKEN = re.compile(r"[-(]?\d[\d.,' \u00a0\u202f]*\d|[-(]?\d")
_THOUSANDS_SPACE = re.compile(r"(?<=\d)[ '\u00a0\u202f](?=\d{3}\b)")


@dataclass(frozen=True)
class NumberParse:
    value: Decimal | None
    uncertain: bool
    reason: str | None
    #: The convention this value proves on its own, if any.
    evidence: NumberConvention | None = None


def _valid_groups(int_part: str, sep: str) -> bool:
    groups = int_part.split(sep)
    return 1 <= len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])


def parse_number(raw: str, convention: NumberConvention | None = None) -> NumberParse:
    """Parse one number with either convention ('1.234,56' or '1,234.56')."""
    text = _clean(raw)
    match = _NUM_TOKEN.search(text)
    if match is None:
        return NumberParse(None, True, "no number found")
    token = match.group(0)
    negative = token.startswith(("-", "("))
    token = token.lstrip("-(")
    token = _THOUSANDS_SPACE.sub("", token).replace(" ", "")
    if any(c in token for c in "'\u00a0\u202f"):
        return NumberParse(None, True, "unrecognised digit grouping")

    dots, commas = token.count("."), token.count(",")
    evidence: NumberConvention | None = None
    if dots and commas:
        decimal_sep = "." if token.rfind(".") > token.rfind(",") else ","
        thousands = "," if decimal_sep == "." else "."
        int_part, _, frac = token.rpartition(decimal_sep)
        if token.count(decimal_sep) != 1 or not _valid_groups(int_part, thousands):
            return NumberParse(None, True, "inconsistent separators")
        number = int_part.replace(thousands, "") + "." + frac
        evidence = "dot" if decimal_sep == "." else "comma"
    elif dots or commas:
        sep = "." if dots else ","
        count = dots or commas
        int_part, _, frac = token.rpartition(sep)
        if count > 1:
            if not _valid_groups(token, sep):
                return NumberParse(None, True, "inconsistent separators")
            number = token.replace(sep, "")  # repeated separator = thousands grouping
            evidence = "comma" if sep == "." else "dot"
        elif len(frac) != 3 or int_part in {"", "0"} or len(int_part) > 3:
            # Cannot be a thousands group, so the separator is the decimal mark.
            number = int_part + "." + frac
            evidence = "dot" if sep == "." else "comma"
        elif convention is not None:
            is_decimal = (sep == ".") == (convention == "dot")
            number = int_part + ("." if is_decimal else "") + frac
        else:
            return NumberParse(
                None, True, f"ambiguous separator in {token!r} without a document convention"
            )
    else:
        number = token
    try:
        value = Decimal(number)
    except InvalidOperation:
        return NumberParse(None, True, "not a number")
    return NumberParse(-value if negative else value, False, None, evidence)


def infer_number_convention(raws: list[str]) -> NumberConvention | None:
    """Convention proven by unambiguous values; None if absent or contradictory."""
    seen = {p.evidence for r in raws if (p := parse_number(r)).evidence is not None}
    return seen.pop() if len(seen) == 1 else None


def _decimal_str(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return text if text != "-0" else "0"


def normalize_money(raw: str, ctx: DocContext) -> Normalized:
    parsed = parse_number(raw, ctx.number_convention)
    if parsed.value is None:
        return _uncertain(parsed.reason or "unparseable amount")
    return Normalized(_decimal_str(parsed.value))


_UNIT_TOKEN = re.compile(r"[A-Za-z][A-Za-z.]*")


def normalize_quantity(raw: str, ctx: DocContext) -> Normalized:
    parsed = parse_number(raw, ctx.number_convention)
    if parsed.value is None:
        return _uncertain(parsed.reason or "unparseable quantity")
    unit_match = _UNIT_TOKEN.search(_clean(raw))
    unit = unit_match.group(0).rstrip(".").upper() if unit_match else None
    canonical = _decimal_str(parsed.value) + (f" {unit}" if unit else "")
    return Normalized(canonical, unit=unit)


def normalize_count(raw: str, ctx: DocContext) -> Normalized:
    parsed = parse_number(raw, ctx.number_convention)
    if parsed.value is None:
        return _uncertain(parsed.reason or "unparseable count")
    if parsed.value != parsed.value.to_integral_value() or parsed.value < 0:
        return _uncertain("count is not a non-negative whole number")
    return Normalized(str(int(parsed.value)))


# Units may follow the number directly ("640.5kg"), so the left edge is "not a letter"
# rather than a word boundary (found in the 2026-11-16 feasibility test).
_KG = re.compile(r"(?<![A-Za-z])(kgs?|kilo(gram)?s?)\b", re.IGNORECASE)
_LB = re.compile(r"(?<![A-Za-z])(lbs?|pounds?)\b", re.IGNORECASE)
_TONNE = re.compile(r"(?<![A-Za-z])(t|mt|tonnes?|metric\s+tons?)\b", re.IGNORECASE)


def normalize_weight(raw: str, ctx: DocContext) -> Normalized:
    """Weight in kilograms. A weight without a recognised unit is uncertain."""
    text = _clean(raw)
    parsed = parse_number(text, ctx.number_convention)
    if parsed.value is None:
        return _uncertain(parsed.reason or "unparseable weight")
    if _KG.search(text):
        return Normalized(_decimal_str(parsed.value), unit="KG")
    if _LB.search(text):
        kg = (parsed.value * KG_PER_LB).quantize(Decimal("0.001"))
        return Normalized(_decimal_str(kg), unit="LB")
    if _TONNE.search(text):
        return Normalized(_decimal_str(parsed.value * 1000), unit="T")
    return _uncertain("weight has no recognised unit")


# --- Dates ---

_MONTHS = {
    m: i + 1
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ]
    )
    for m in names
}
_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_NUMERIC = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b")
_TEXTUAL_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s.-]+([A-Za-z]{3,9})\.?[\s.,-]+(\d{4})\b")
_TEXTUAL_MDY = re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b")


def _iso(year: int, month: int, day: int) -> Normalized:
    try:
        return Normalized(date(year, month, day).isoformat())
    except ValueError:
        return _uncertain("not a valid calendar date")


def _numeric_evidence(a: int, b: int) -> DateConvention | None:
    if a > 12 >= b:
        return "DMY"
    if b > 12 >= a:
        return "MDY"
    return None


def normalize_date(raw: str, ctx: DocContext) -> Normalized:
    text = _clean(raw)
    if m := _ISO.search(text):
        return _iso(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if m := _TEXTUAL_DMY.search(text):
        month = _MONTHS.get(m.group(2).lower())
        if month:
            return _iso(int(m.group(3)), month, int(m.group(1)))
    if m := _TEXTUAL_MDY.search(text):
        month = _MONTHS.get(m.group(1).lower())
        if month:
            return _iso(int(m.group(3)), month, int(m.group(2)))
    if m := _NUMERIC.search(text):
        a, b, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        evidence = _numeric_evidence(a, b)
        if a == b:
            return _iso(year, a, b)
        convention = evidence or ctx.date_convention
        if convention is None:
            return _uncertain(
                f"ambiguous day/month order in {m.group(0)!r} without a document convention"
            )
        if evidence is not None and ctx.date_convention not in (None, evidence):
            return _uncertain("date contradicts the document's date convention")
        day, month = (a, b) if convention == "DMY" else (b, a)
        return _iso(year, month, day)
    return _uncertain("unrecognised date format")


def infer_date_convention(raws: list[str]) -> DateConvention | None:
    seen: set[DateConvention] = set()
    for raw in raws:
        m = _NUMERIC.search(_clean(raw))
        if m and (ev := _numeric_evidence(int(m.group(1)), int(m.group(2)))) is not None:
            seen.add(ev)
    return seen.pop() if len(seen) == 1 else None


# --- Currency (ISO 4217) ---

ISO_4217 = frozenset(
    [
        "AED",
        "AFN",
        "ALL",
        "AMD",
        "ANG",
        "AOA",
        "ARS",
        "AUD",
        "AWG",
        "AZN",
        "BAM",
        "BBD",
        "BDT",
        "BGN",
        "BHD",
        "BIF",
        "BMD",
        "BND",
        "BOB",
        "BRL",
        "BSD",
        "BTN",
        "BWP",
        "BYN",
        "BZD",
        "CAD",
        "CDF",
        "CHF",
        "CLP",
        "CNY",
        "COP",
        "CRC",
        "CUP",
        "CVE",
        "CZK",
        "DJF",
        "DKK",
        "DOP",
        "DZD",
        "EGP",
        "ERN",
        "ETB",
        "EUR",
        "FJD",
        "FKP",
        "GBP",
        "GEL",
        "GHS",
        "GIP",
        "GMD",
        "GNF",
        "GTQ",
        "GYD",
        "HKD",
        "HNL",
        "HTG",
        "HUF",
        "IDR",
        "ILS",
        "INR",
        "IQD",
        "IRR",
        "ISK",
        "JMD",
        "JOD",
        "JPY",
        "KES",
        "KGS",
        "KHR",
        "KMF",
        "KPW",
        "KRW",
        "KWD",
        "KYD",
        "KZT",
        "LAK",
        "LBP",
        "LKR",
        "LRD",
        "LSL",
        "LYD",
        "MAD",
        "MDL",
        "MGA",
        "MKD",
        "MMK",
        "MNT",
        "MOP",
        "MRU",
        "MUR",
        "MVR",
        "MWK",
        "MXN",
        "MYR",
        "MZN",
        "NAD",
        "NGN",
        "NIO",
        "NOK",
        "NPR",
        "NZD",
        "OMR",
        "PAB",
        "PEN",
        "PGK",
        "PHP",
        "PKR",
        "PLN",
        "PYG",
        "QAR",
        "RON",
        "RSD",
        "RUB",
        "RWF",
        "SAR",
        "SBD",
        "SCR",
        "SDG",
        "SEK",
        "SGD",
        "SHP",
        "SLE",
        "SOS",
        "SRD",
        "SSP",
        "STN",
        "SVC",
        "SYP",
        "SZL",
        "THB",
        "TJS",
        "TMT",
        "TND",
        "TOP",
        "TRY",
        "TTD",
        "TWD",
        "TZS",
        "UAH",
        "UGX",
        "USD",
        "UYU",
        "UZS",
        "VES",
        "VND",
        "VUV",
        "WST",
        "XAF",
        "XCD",
        "XOF",
        "XPF",
        "YER",
        "ZAR",
        "ZMW",
        "ZWL",
    ]
)
_UNAMBIGUOUS_SYMBOLS = {
    "€": "EUR",
    "£": "GBP",
    "₹": "INR",
    "₩": "KRW",
    "₺": "TRY",
    "₫": "VND",
    "₱": "PHP",
    "₦": "NGN",
    "₪": "ILS",
    "₴": "UAH",
    "US$": "USD",
    "A$": "AUD",
    "C$": "CAD",
    "HK$": "HKD",
    "S$": "SGD",
    "NZ$": "NZD",
    "R$": "BRL",
}
_AMBIGUOUS_SYMBOLS = ("$", "¥", "kr", "Fr")
_CODE = re.compile(r"\b([A-Za-z]{3})\b")


def normalize_currency(raw: str, ctx: DocContext | None = None) -> Normalized:
    text = _clean(raw)
    codes = {c.upper() for c in _CODE.findall(text) if c.upper() in ISO_4217}
    if len(codes) == 1:
        return Normalized(codes.pop())
    if len(codes) > 1:
        return _uncertain("more than one currency code")
    for symbol in sorted(_UNAMBIGUOUS_SYMBOLS, key=len, reverse=True):
        if symbol in text:
            return Normalized(_UNAMBIGUOUS_SYMBOLS[symbol])
    if any(s in text for s in _AMBIGUOUS_SYMBOLS):
        return _uncertain("currency symbol is used by several currencies")
    return _uncertain("no ISO 4217 currency found")


# --- Containers, references, parties ---

_CONTAINER = re.compile(r"^[A-Z]{3}[UJZ]\d{7}$")


def canonical_container(raw: str) -> Normalized:
    text = re.sub(r"[\s\-./]", "", _clean(raw)).upper()
    if not _CONTAINER.fullmatch(text):
        return Normalized(text or None, True, "not in ISO 6346 owner/category/serial/check form")
    return Normalized(text)


def normalize_reference(raw: str) -> Normalized:
    text = re.sub(r"[\s\-_/.#:]", "", _clean(raw)).casefold()
    return Normalized(text or None, uncertain=not text, reason=None if text else "empty")


def normalize_name(raw: str) -> Normalized:
    """Legacy (schema-v1) normalization for free-text names; kept for old rows."""
    text = re.sub(r"[\s,.;]+", " ", _clean(raw)).strip().casefold()
    return Normalized(text or None, uncertain=not text, reason=None if text else "empty")


def _letters_only(text: str) -> str:
    """NFKC, punctuation removed, whitespace collapsed, case-folded."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(" " if unicodedata.category(ch).startswith("P") else ch for ch in text)
    return " ".join(text.split()).casefold()


def normalize_party_name(raw: str) -> Normalized:
    """Party names compare by case, whitespace and punctuation only (B3, dev pass 1)."""
    text = _letters_only(raw)
    return Normalized(text or None, uncertain=not text, reason=None if text else "empty")


_PORT_WORD = re.compile(r"\bport(?:\s+of)?\s+(?=\S)", re.IGNORECASE)


def normalize_place(raw: str) -> Normalized:
    """Places compare as port and country (B4, dev pass 1). The raw value is kept by the
    caller. From a multi-line block, the first line with a comma ("City, Country") is
    used; text after a "Port"/"Port of" word is kept, so street parts before it drop."""
    lines = [line.strip() for line in unicodedata.normalize("NFKC", raw).splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return Normalized(None, uncertain=True, reason="empty")
    line = next((x for x in lines if "," in x), lines[0])
    matches = list(_PORT_WORD.finditer(line))
    if matches:
        line = line[matches[-1].end() :]
    text = _letters_only(line)
    return Normalized(text or None, uncertain=not text, reason=None if text else "empty")


def normalize(kind: str, raw: str | None, ctx: DocContext) -> Normalized:
    """Dispatch by field kind (see schemas.FIELD_KINDS). Absent raw → absent value."""
    if raw is None or not raw.strip():
        return Normalized(None)
    match kind:
        case "money":
            return normalize_money(raw, ctx)
        case "quantity":
            return normalize_quantity(raw, ctx)
        case "count":
            return normalize_count(raw, ctx)
        case "weight":
            return normalize_weight(raw, ctx)
        case "date":
            return normalize_date(raw, ctx)
        case "currency":
            return normalize_currency(raw, ctx)
        case "container":
            return canonical_container(raw)
        case "reference":
            return normalize_reference(raw)
        case "party":
            return normalize_party_name(raw)
        case "place":
            return normalize_place(raw)
        case _:
            return Normalized(_clean(raw))


def number_of(canonical: str | None) -> Decimal | None:
    """Parse a canonical numeric string (possibly followed by a unit) back to Decimal."""
    if canonical is None:
        return None
    try:
        return Decimal(canonical.split(" ", 1)[0])
    except InvalidOperation:
        return None
