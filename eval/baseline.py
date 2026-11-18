"""Arm B: deterministic baseline (pre-registration §5). No model calls.

Input: the same page text as the full workflow (text layer, or the same cached Tesseract
text; B cannot read page images). Document type from the production rule classifier
(inconclusive → other_unknown, nothing extracted). Field values from regex/keyword rules,
then the identical normalization, validation and reconciliation (eval/workspace.py).

Development rule: every label and pattern below was written from DEV bundles (template
families F1-F2) only. Held-out families were never used to write or tune a rule. The
rule count and development time are recorded in docs/evaluation/baseline-effort.md.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cargomind.pipeline.classification import classify
from cargomind.pipeline.schemas import PAGE_SCHEMAS
from cargomind.pipeline.types import DocType
from cargomind.services.results import FlatValue, Provenance
from cargomind.services.versions import PIPELINE_VERSION
from eval.pagetext import PageText
from eval.workspace import DocInput

#: baseline-v2 (after dev pass 1, B3): parties are split into name and address like the
#: extraction schema (schema-v2), for fairness; only the name is reconciled.
BASELINE_VERSION = "baseline-v2"

# --- scalar labels seen in dev documents (F1 "Label: value", F2 "Label value") --------------
LABELS: dict[str, tuple[str, ...]] = {
    "invoice_number": (r"Invoice No\.:", r"Invoice Number"),
    "invoice_date": (r"Invoice Date:", r"Date of Invoice"),
    "order_date": (r"Order Date:?",),
    "po_number": (r"PO Number:", r"Order Reference", r"Shipper's Ref \(PO\):", r"Order Number"),
    "packing_list_number": (r"Packing List No\.:", r"Packing List Number"),
    "bl_number": (r"B/L No\.:", r"B/L Number"),
    "reference_number": (r"Reference:", r"Instruction Ref"),
    "certificate_number": (r"Certificate No\.:", r"Certificate Number"),
    "currency": (r"Currency:", r"Currency Code"),
    "origin": (r"Port of Loading:", r"Loading Port", r"Place of Loading:", r"Loaded at"),
    "destination": (
        r"Port of Discharge:",
        r"Discharge Port:?",
        r"(?<!Loading\x20)(?<!Discharge\x20)Port(?!\x20of)",
    ),
    "invoice_total": (r"Invoice Total:", r"Total Amount"),
    "total_amount": (r"Order Total:", r"Total Amount"),
    "total_quantity": (r"Total Quantity:", r"Total Qty"),
    "package_count": (r"Total Packages:", r"No\. of Packages"),
    "gross_weight": (r"Gross Weight:", r"Gross Wt"),
    "net_weight": (r"Net Weight:", r"Net Wt"),
}
PARTY_LABELS: dict[str, tuple[str, ...]] = {
    "shipper": (r"Shipper:", r"Exporter:?", r"Vendor:", r"Supplier"),
    "consignee": (r"Consignee:", r"Importer", r"Ship To:", r"Buyer", r"Deliver [Tt]o:?"),
}
CONTAINER_LABELS = (r"Container No\.:", r"Containers")

# Value shapes (from dev values); a label match whose value does not fit is ignored.
_NUM = r"\d[\d.,]*"
SHAPES: dict[str, str] = {
    "invoice_number": r"[A-Z]{2,}[-A-Z0-9]*\d",
    "po_number": r"[A-Z]{2,}[-A-Z0-9]*\d",
    "packing_list_number": r"[A-Z]{2,}[-A-Z0-9]*\d",
    "bl_number": r"[A-Z]{2,}[-A-Z0-9]*\d",
    "reference_number": r"[A-Z]{2,}[-A-Z0-9]*\d",
    "certificate_number": r"[A-Z]{2,}[-A-Z0-9]*\d",
    "invoice_date": r".*\d.*",
    "order_date": r".*\d.*",
    "currency": r"[A-Z]{3}|€|£|US\$",
    "origin": r"[A-Za-z].*",
    "destination": r"[A-Za-z].*",
    "invoice_total": _NUM,
    "total_amount": _NUM,
    "total_quantity": _NUM + r"(?:\s*pcs)?",
    "package_count": _NUM,
    "gross_weight": _NUM + r"\s*(?:kg|lb)",
    "net_weight": _NUM + r"\s*(?:kg|lb)",
}
_CONTAINER = re.compile(r"\b[A-Z]{4}[ -]?(?:\d[ -]?){6}\d\b")

# --- line-item tables (dev headers) ------------------------------------------------------
COLUMN_HEADERS: tuple[tuple[str, str], ...] = (
    ("Description of Goods", "description"),
    ("Description", "description"),
    ("Unit Price", "unit_price"),
    ("Line Total", "line_total"),
    ("Amount", "line_total"),
    ("Quantity", "quantity"),
    ("Qty", "quantity"),
    ("Cartons", "packages"),
    ("Pkgs", "packages"),
    ("Gross Wt", "gross"),
    ("Net Wt", "net"),
    ("Gross", "gross"),
    ("Net", "net"),
    ("No.", "no"),
)
_UNITS = {"pcs", "kg", "lb"}
_CELL = re.compile(r"^\d[\d.,]*$")
_PATH = {
    "description": "description",
    "quantity": "quantity",
    "unit_price": "unit_price",
    "line_total": "line_total",
    "packages": "package_count",
    "gross": "gross_weight",
    "net": "net_weight",
}


# --- OCR tolerance (from dev scans): stray symbols, dash/quote variants, glued units -------
_JUNK = re.compile("[~_\u00a9\u00ae\u201c\u201d\u2018\u2019|\u00ab\u00bb\u00a2\u00a7]")
_DASHES = re.compile("[\u2014\u2013]")
_GLUED_UNIT = re.compile(r"(?<=\d)[:.]?(kg|lb|pcs)\b")
_LEAD = re.compile(r"^[\s\-.:,;'\"]+")


def clean_line(line: str) -> str:
    line = _DASHES.sub("-", _JUNK.sub(" ", line))
    line = _GLUED_UNIT.sub(r" \1", line)
    return " ".join(line.split())


def flex(label: str) -> str:
    """A label pattern tolerant of OCR spacing: literal spaces become optional."""
    return label.replace(r"\.", r"[.,]?").replace(r"\ ", r"\s*").replace(" ", r"\s*")


_TRAIL = re.compile(r"[\s:;,]+$")


def strip_value(value: str) -> str:
    return _TRAIL.sub("", _LEAD.sub("", value)).strip()


def rule_count() -> int:
    """Patterns written for the baseline (for the pre-registration effort record)."""
    return (
        sum(len(v) for v in LABELS.values())
        + sum(len(v) for v in PARTY_LABELS.values())
        + len(CONTAINER_LABELS)
        + len(SHAPES)
        + 1  # container token pattern
        + len(COLUMN_HEADERS)
        + 3  # numeric cell, unit attachment, row-number stripping
        + 8  # OCR tolerance: junk, dashes, glued units, leading/trailing junk, spaces, "." / ","
    )


_ALL_LABELS = (
    [p for v in LABELS.values() for p in v]
    + [p for v in PARTY_LABELS.values() for p in v]
    + list(CONTAINER_LABELS)
)
_CUT = re.compile(r"\s+(?:" + "|".join(flex(x) for x in _ALL_LABELS) + r")(?:\s|$)", re.IGNORECASE)


@dataclass
class Found:
    path: str
    value: str
    excerpt: str


def _scalar(lines: list[str], name: str) -> Found | None:
    shape = re.compile(rf"(?:{SHAPES[name]})")
    for label in LABELS[name]:
        pattern = re.compile(rf"(?:^|\s){flex(label)}[.:]?\s*(?P<v>.*?)\s*$", re.IGNORECASE)
        for line in lines:
            m = pattern.search(line)
            if not m:
                continue
            value = strip_value(_CUT.split(m.group("v"))[0])
            if value and shape.fullmatch(value):
                return Found(name, value, line)
    return None


_ANY_LABEL = re.compile(
    "|".join(
        rf"(?:^|\s){flex(label)}"
        for labels in (*LABELS.values(), *PARTY_LABELS.values(), CONTAINER_LABELS)
        for label in labels
    ),
    re.IGNORECASE,
)


def _party(lines: list[str], name: str) -> list[Found]:
    """The party block under its label: the first line is the name (`<party>.name`); up to
    two following lines, cut at a column boundary and stopping at another label, are the
    address (`<party>.address`, extracted and shown, not reconciled)."""
    for label in PARTY_LABELS[name]:
        head = re.compile(rf"^{flex(label)}[.:]?(?:\s|$)", re.IGNORECASE)
        for i, line in enumerate(lines[:-1]):
            if head.search(line):
                nxt = lines[i + 1]
                value = strip_value(_CUT.split(nxt)[0])
                if value and re.search(r"[A-Za-z]{2}", value):
                    found = [Found(f"{name}.name", value, nxt)]
                    address: list[str] = []
                    for extra in lines[i + 2 : i + 4]:
                        part = strip_value(_CUT.split(extra)[0])
                        if not part or _ANY_LABEL.search(part):
                            break
                        address.append(part)
                    if address:
                        found.append(
                            Found(f"{name}.address", "\n".join(address), "\n".join(address))
                        )
                    return found
    return []


def _containers(lines: list[str]) -> list[Found]:
    for label in CONTAINER_LABELS:
        for line in lines:
            if re.search(rf"(?:^|\s){flex(label)}[.:]?(?:\s|$)", line, re.IGNORECASE):
                tokens = _CONTAINER.findall(line)
                if tokens:
                    return [Found(f"container_numbers[{i}]", t, line) for i, t in enumerate(tokens)]
    return []


def _header(line: str) -> list[str] | None:
    """Column keys of a table header line, left to right, or None."""
    rest, cols = line, []
    while rest.strip():
        rest = rest.strip()
        for text, key in COLUMN_HEADERS:
            if rest.startswith(text) and (len(rest) == len(text) or rest[len(text)] == " "):
                cols.append(key)
                rest = rest[len(text) :]
                break
        else:
            first, _, tail = rest.partition(" ")
            if len(first) > 2:  # an unknown word: not a header line
                return None
            rest = tail  # a short OCR noise token between headers
    return cols if "description" in cols and len(cols) >= 3 else None


def _cells_from_right(tokens: list[str], n: int) -> tuple[list[str], list[str]] | None:
    cells: list[str] = []
    i = len(tokens)
    while len(cells) < n and i > 0:
        tok = tokens[i - 1]
        if tok in _UNITS and i >= 2 and _CELL.match(tokens[i - 2]):
            cells.insert(0, f"{tokens[i - 2]} {tok}")
            i -= 2
        elif _CELL.match(tok):
            cells.insert(0, tok)
            i -= 1
        else:
            return None
    return (tokens[:i], cells) if len(cells) == n else None


def _lines(lines: list[str]) -> list[Found]:
    out: list[Found] = []
    cols: list[str] | None = None
    index = 0
    for line in lines:
        header = _header(line)
        if header:
            cols = header
            continue
        if cols is None or set(line.strip()) <= {"-"}:
            continue
        numeric = [c for c in cols if c not in {"description", "no"}]
        tokens = [t for t in line.split() if re.search(r"[A-Za-z0-9]", t)]
        parsed = _cells_from_right(tokens, len(numeric))
        if parsed is None:
            if out:  # end of the table on this page
                cols = None
            continue
        desc_tokens, cells = parsed
        if cols[0] == "no" and desc_tokens and desc_tokens[0].isdigit():
            desc_tokens = desc_tokens[1:]
        if not desc_tokens:
            continue
        values = dict(zip(numeric, cells, strict=True))
        values["description"] = " ".join(desc_tokens)
        for key, value in values.items():
            out.append(Found(f"line_items[{index}].{_PATH[key]}", value, line))
        index += 1
    return out


def extract_page(doc_type: DocType, text: str) -> list[FlatValue]:
    """Regex/keyword extraction of one page; only fields of the document type's schema."""
    if doc_type not in PAGE_SCHEMAS:
        return []
    allowed = set(PAGE_SCHEMAS[doc_type].model_fields)
    lines = [clean_line(ln) for ln in text.splitlines() if clean_line(ln)]
    found: list[Found] = []
    for name in LABELS:
        if name in allowed and (f := _scalar(lines, name)) is not None:
            found.append(f)
    for name in PARTY_LABELS:
        if name in allowed:
            found += _party(lines, name)
    if "container_numbers" in allowed:
        found += _containers(lines)
    if "line_items" in allowed:
        found += _lines(lines)
    return [FlatValue(f.path, f.value, f.excerpt) for f in found]


def classify_document(texts: Iterable[str]) -> DocType:
    result = classify(list(texts))
    return result.doc_type if result.doc_type is not None else DocType.other_unknown


def bundle_inputs(folder: Path, truth: dict[str, Any], pagetext: PageText) -> list[DocInput]:
    """B's extraction for every document of a bundle (no model calls)."""
    docs = []
    for d in truth["documents"]:
        path = folder / d["file"]
        pages = pagetext.read(path)
        texts = [t for t, _ in pages]
        doc_type = classify_document(texts)
        values = [extract_page(doc_type, t) if src != "unavailable" else [] for t, src in pages]
        verify = [t if src != "unavailable" else None for t, src in pages]
        docs.append(DocInput(d["doc_id"], doc_type.value, path, values, verify))
    return docs


BASELINE_PROV = Provenance(
    provider="none",
    model="baseline-regex",
    model_version=BASELINE_VERSION,
    prompt_version="none",
    pipeline_version=PIPELINE_VERSION,
    schema_attempt=1,
)
