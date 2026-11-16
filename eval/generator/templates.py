"""Layout template families per document type (pre-registration §4).

Five families differ in label wording, layout style, font, table column order and whether
units are printed in table cells. Dev bundles use F1-F2 only; held-out bundles use F3-F5
only, so held-out layouts are never seen while prompts and baseline rules are developed.

Rendering returns the pages and the ground-truth field list: every printed schema field
with its exact printed text and page (line items indexed per page, as the pipeline does).
"""

from __future__ import annotations

from dataclasses import dataclass

from eval.generator.pdf import BOLD, PageLayout, Rule, Text
from eval.generator.values import (
    DocValues,
    Line,
    Style,
    fmt_container,
    fmt_currency,
    fmt_date,
    fmt_int,
    fmt_money,
    fmt_party,
    fmt_qty,
    printed_weight,
)

DEV_FAMILIES = ("F1", "F2")
HELDOUT_FAMILIES = ("F3", "F4", "F5")
FAMILIES = DEV_FAMILIES + HELDOUT_FAMILIES
_IDX = {f: i for i, f in enumerate(FAMILIES)}

# Generic labels per family, in family order F1..F5.
LABELS: dict[str, tuple[str, str, str, str, str]] = {
    "invoice_number": ("Invoice No.:", "Invoice Number", "INVOICE NO.", "Inv #", "INVOICE REF"),
    "invoice_date": ("Invoice Date:", "Date of Invoice", "DATE", "Dated", "ISSUE DATE"),
    "po_number": ("PO Number:", "Order Reference", "CUSTOMER PO", "Your order", "ORDER REF"),
    "shipper": ("Shipper:", "Exporter", "SELLER", "From", "SHIPPER / EXPORTER"),
    "consignee": ("Consignee:", "Importer", "BUYER", "To", "CONSIGNEE"),
    "origin": ("Port of Loading:", "Loading Port", "POL", "Loaded at", "PORT OF LOADING"),
    "destination": (
        "Port of Discharge:",
        "Discharge Port",
        "POD",
        "Discharged at",
        "PORT OF DISCHARGE",
    ),
    "currency": ("Currency:", "Currency Code", "CCY", "Currency", "CURRENCY"),
    "invoice_total": ("Invoice Total:", "Total Amount", "TOTAL DUE", "Amount payable", "TOTAL"),
    "total_amount": ("Order Total:", "Total Amount", "ORDER VALUE", "Order value", "TOTAL"),
    "total_quantity": ("Total Quantity:", "Total Qty", "TOTAL UNITS", "Units", "QUANTITY"),
    "package_count": ("Total Packages:", "No. of Packages", "PKGS", "Cartons", "PACKAGES"),
    "gross_weight": ("Gross Weight:", "Gross Wt", "G.W.", "Gross mass", "GROSS"),
    "net_weight": ("Net Weight:", "Net Wt", "N.W.", "Net mass", "NET"),
    "container_numbers": ("Container No.:", "Containers", "EQUIPMENT", "Boxes", "CONTAINER(S)"),
    "packing_list_number": ("Packing List No.:", "Packing List Number", "PL NO.", "PL #", "REF"),
    "bl_number": ("B/L No.:", "B/L Number", "B/L NO.", "Waybill #", "B/L NUMBER"),
    "order_date": ("Order Date:", "Order Date", "ORDER DATE", "Ordered", "ORDER DATE"),
    "reference_number": ("Reference:", "Instruction Ref", "DI NO.", "Ref #", "INSTRUCTION NO."),
    "certificate_number": (
        "Certificate No.:",
        "Certificate Number",
        "CERT NO.",
        "Cert #",
        "CERTIFICATE NO.",
    ),
}

# Per-document-type overrides (same family order).
OVERRIDES: dict[str, dict[str, tuple[str, str, str, str, str]]] = {
    "purchase_order": {
        "shipper": ("Vendor:", "Supplier", "VENDOR", "Supplier", "VENDOR"),
        "consignee": ("Ship To:", "Buyer", "SHIP TO", "Ship to", "BUYER / SHIP TO"),
        "po_number": ("PO Number:", "Order Number", "PO NO.", "Order #", "ORDER NO."),
    },
    "delivery_instruction": {
        "consignee": ("Deliver To:", "Deliver to", "DELIVER TO", "Deliver to", "DELIVER TO"),
        "destination": ("Discharge Port:", "Port", "POD", "At port", "PORT"),
    },
    "supporting_certificate": {
        "shipper": ("Exporter:", "Exporter", "EXPORTER", "Exporter", "EXPORTER"),
        "origin": ("Place of Loading:", "Loaded at", "LOADING", "Loaded at", "PLACE OF LOADING"),
    },
    "bill_of_lading": {
        "po_number": ("Shipper's Ref (PO):", "Order Reference", "PO REF", "Your order", "PO NO."),
    },
}

TITLES: dict[str, tuple[str, str, str, str, str]] = {
    "commercial_invoice": (
        "COMMERCIAL INVOICE",
        "Commercial Invoice",
        "COMMERCIAL INVOICE",
        "Commercial invoice",
        "COMMERCIAL INVOICE / ORIGINAL",
    ),
    "packing_list": (
        "PACKING LIST",
        "Packing List",
        "PACKING LIST",
        "Packing slip",
        "PACKING LIST / WEIGHT NOTE",
    ),
    "bill_of_lading": (
        "BILL OF LADING",
        "Bill of Lading",
        "SEA WAYBILL",
        "Combined transport bill of lading",
        "BILL OF LADING - NON-NEGOTIABLE COPY",
    ),
    "purchase_order": (
        "PURCHASE ORDER",
        "Purchase Order",
        "PURCHASE ORDER",
        "Purchase order",
        "PURCHASE ORDER CONFIRMATION",
    ),
    "delivery_instruction": (
        "DELIVERY INSTRUCTION",
        "Delivery Instructions",
        "DELIVERY ORDER",
        "Delivery instruction",
        "DELIVERY INSTRUCTIONS",
    ),
    "supporting_certificate": (
        "CERTIFICATE OF ORIGIN",
        "Certificate of Origin",
        "CERTIFICATE OF ORIGIN",
        "Certificate of conformity",
        "CERTIFICATE OF INSPECTION",
    ),
}

COLUMNS: dict[str, tuple[str, str, str, str, str]] = {
    "no": ("No.", "#", "ITEM", "Pos", "LN"),
    "description": ("Description", "Description of Goods", "GOODS", "Item", "DESCRIPTION"),
    "quantity": ("Qty", "Quantity", "UNITS", "Qty", "QTY"),
    "unit_price": ("Unit Price", "Unit Price", "PRICE", "Each", "UNIT PRICE"),
    "line_total": ("Amount", "Line Total", "VALUE", "Total", "AMOUNT"),
    "packages": ("Pkgs", "Cartons", "CTNS", "Pkgs", "PACKAGES"),
    "gross": ("Gross", "Gross Wt", "G.W.", "Gross", "GROSS"),
    "net": ("Net", "Net Wt", "N.W.", "Net", "NET"),
}

#: Column order per family (numeric columns move; description stays wide).
ORDER = {
    "money": (
        ("no", "description", "quantity", "unit_price", "line_total"),
        ("description", "quantity", "unit_price", "line_total"),
        ("no", "description", "unit_price", "quantity", "line_total"),
        ("description", "line_total", "quantity", "unit_price"),
        ("quantity", "description", "unit_price", "line_total"),
    ),
    "packing": (
        ("description", "quantity", "packages", "gross", "net"),
        ("description", "packages", "quantity", "net", "gross"),
        ("no", "description", "quantity", "packages", "net", "gross"),
        ("description", "gross", "net", "packages", "quantity"),
        ("packages", "description", "quantity", "gross", "net"),
    ),
}
WIDTH = {
    "no": 28,
    "description": 190,
    "quantity": 62,
    "unit_price": 72,
    "line_total": 84,
    "packages": 52,
    "gross": 76,
    "net": 76,
}


@dataclass(frozen=True)
class Family:
    id: str
    style: str  # kv | two_col | grid | inline | banner
    font: str
    size: float
    cap_first: int  # table rows on the first page
    cap_next: int  # table rows on later pages
    cell_units: bool  # units printed in cells (else in the column header)
    repeat_ref: bool  # continuation pages repeat the document reference


FAMILY_SPECS = {
    "F1": Family("F1", "kv", "F1", 9.5, 9, 20, True, True),
    "F2": Family("F2", "two_col", "F3", 10.0, 8, 18, True, False),
    "F3": Family("F3", "grid", "F1", 9.0, 7, 18, False, True),
    "F4": Family("F4", "inline", "F5", 8.5, 10, 22, True, False),
    "F5": Family("F5", "banner", "F3", 9.5, 7, 17, False, True),
}

TruthField = tuple[str, str, int]  # (field path, printed text, page)


def label(doc_type: str, key: str, family: str) -> str:
    table = OVERRIDES.get(doc_type, {}).get(key) or LABELS[key]
    return table[_IDX[family]]


def _w(text: str, f: Family, size: float | None = None) -> float:
    per = 0.62 if f.font == "F5" else 0.52
    return len(text) * (size or f.size) * per


class _Writer:
    """Places text top-down on pages; records the ground-truth field list."""

    def __init__(self, doc: DocValues, family: Family) -> None:
        self.doc, self.f = doc, family
        self.pages: list[PageLayout] = [PageLayout()]
        self.fields: list[TruthField] = []
        self.y = 750.0

    @property
    def page(self) -> int:
        return len(self.pages)

    def text(self, x: float, text: str, *, bold: bool = False, size: float | None = None) -> None:
        font = BOLD.get(self.f.font, self.f.font) if bold else self.f.font
        self.pages[-1].texts.append(Text(x, self.y, text, font, size or self.f.size))

    def rule(self, x1: float, x2: float, dy: float = 4) -> None:
        self.pages[-1].rules.append(Rule(x1, self.y - dy, x2, self.y - dy))

    def down(self, lines: float = 1) -> None:
        self.y -= self.f.size * 1.55 * lines
        if self.y < 40:
            raise ValueError("page overflow")  # template bug: fail loudly

    def new_page(self) -> None:
        self.pages.append(PageLayout())
        self.y = 750.0

    def truth(self, path: str, raw: str) -> None:
        self.fields.append((path, raw, self.page))


# --- header items -------------------------------------------------------------------------


@dataclass(frozen=True)
class _Item:
    key: str  # label key
    text: str  # printed value text
    truths: tuple[tuple[str, str], ...]  # (path, raw) contained in `text`


def _scalar(key: str, raw: str | None) -> _Item | None:
    return None if raw is None else _Item(key, raw, ((key, raw),))


def header_items(doc: DocValues) -> tuple[list[_Item], list[tuple[str, str, tuple[str, str]]]]:
    """Reference-like items and party blocks (label key, printed name, address)."""
    s = doc.style
    items: list[_Item | None] = []
    ref_keys = [k for k in doc.refs]
    for k in ref_keys:
        items.append(_scalar(k, doc.refs[k]))
    if doc.doc_date is not None:
        key = "order_date" if doc.doc_type == "purchase_order" else "invoice_date"
        items.append(_scalar(key, fmt_date(doc.doc_date, s)))
    if doc.currency is not None:
        items.append(_scalar("currency", fmt_currency(doc.currency, s)))
    for k in ("origin", "destination"):
        if k in doc.places and doc.places[k] is not None:
            place = doc.places[k]
            assert place is not None  # noqa: S101
            items.append(_scalar(k, place.name))
    if doc.containers:
        raws = [fmt_container(c, s) for c in doc.containers]
        items.append(
            _Item(
                "container_numbers",
                ", ".join(raws),
                tuple((f"container_numbers[{i}]", r) for i, r in enumerate(raws)),
            )
        )
    parties = []
    for k in ("shipper", "consignee"):
        p = doc.parties.get(k)
        if p is not None:
            parties.append((k, fmt_party(p, s), p.address))
    return [i for i in items if i is not None], parties


def total_items(doc: DocValues) -> list[_Item]:
    s = doc.style
    out: list[_Item | None] = []
    if doc.doc_type in {"commercial_invoice", "packing_list", "purchase_order"}:
        q = doc.total_quantity
        out.append(_scalar("total_quantity", None if q is None else fmt_qty(q, s)))
    if doc.doc_type in {
        "commercial_invoice",
        "packing_list",
        "bill_of_lading",
        "delivery_instruction",
    }:
        n = doc.package_count
        out.append(_scalar("package_count", None if n is None else fmt_int(n, s)))
    if doc.doc_type in {"commercial_invoice", "packing_list", "bill_of_lading"}:
        for key, kg in (("gross_weight", doc.gross_kg), ("net_weight", doc.net_kg)):
            out.append(_scalar(key, None if kg is None else printed_weight(kg, s)[0]))
    if doc.amount is not None:
        key = "invoice_total" if doc.doc_type == "commercial_invoice" else "total_amount"
        out.append(_scalar(key, fmt_money(doc.amount, s)))
    return [i for i in out if i is not None]


# --- layout styles --------------------------------------------------------------------------


def _emit_item(w: _Writer, x: float, item: _Item, lab: str, value_x: float | None = None) -> float:
    """Draw label and value; return the x after the value."""
    if value_x is None:
        text = f"{lab} {item.text}"
        w.text(x, text)
        end = x + _w(text, w.f)
    else:
        w.text(x, lab)
        w.text(value_x, item.text)
        end = value_x + _w(item.text, w.f)
    for path, raw in item.truths:
        w.truth(path, raw)
    return end


def _party_block(
    w: _Writer, x: float, lab: str, name: str, addr: tuple[str, str], key: str
) -> None:
    w.text(x, lab, bold=True)
    w.down()
    w.text(x, name)
    w.truth(key, name)
    w.down()
    w.text(x, addr[0])
    w.down()
    w.text(x, addr[1])
    w.down()


def _header(
    w: _Writer, items: list[_Item], parties: list[tuple[str, str, tuple[str, str]]]
) -> None:
    f, dt = w.f, w.doc.doc_type
    wide: list[_Item] = []
    if f.style in {"two_col", "grid", "banner"}:
        wide = [i for i in items if len(i.text) > 22]
        items = [i for i in items if len(i.text) <= 22]
    if f.style == "kv":
        for item in items:
            _emit_item(w, 50, item, label(dt, item.key, f.id))
            w.down()
        w.down(0.5)
        for key, name, addr in parties:
            _party_block(w, 50, label(dt, key, f.id), name, addr, key)
            w.down(0.4)
    elif f.style == "two_col":
        top = w.y
        for key, name, addr in parties:
            _party_block(w, 50, label(dt, key, f.id), name, addr, key)
        left_end = w.y
        w.y = top
        for item in items:
            _emit_item(w, 330, item, label(dt, item.key, f.id), value_x=440)
            w.down()
        w.y = min(w.y, left_end)
        w.down(0.5)
    elif f.style == "grid":
        pairs = [items[i : i + 2] for i in range(0, len(items), 2)]
        for pair in pairs:
            w.rule(45, 565, dy=-f.size)
            for j, item in enumerate(pair):
                x = 50.0 + j * 258
                w.text(x, label(dt, item.key, f.id), size=f.size - 1.5, bold=True)
                _emit_item(w, x, item, "", value_x=x + 70)
            w.down()
        w.rule(45, 565, dy=-f.size + 2)
        w.down(0.6)
        top = w.y
        for j, (key, name, addr) in enumerate(parties):
            w.y = top
            _party_block(w, 50 + j * 258, label(dt, key, f.id), name, addr, key)
        w.down(0.4)
    elif f.style == "inline":
        x = 50.0
        for item in items:
            lab = label(dt, item.key, f.id)
            width = _w(f"{lab} {item.text}", f) + 18
            if x > 50 and x + width > 560:
                w.down()
                x = 50.0
            x = _emit_item(w, x, item, lab) + 18
        w.down(1.4)
        for key, name, addr in parties:
            lab = label(dt, key, f.id)
            w.text(50, f"{lab}: {name} - {addr[0]}, {addr[1]}")
            w.truth(key, name)
            w.down()
        w.down(0.4)
    else:  # banner: label row, value row, up to three per row
        rows = [items[i : i + 3] for i in range(0, len(items), 3)]
        for row in rows:
            xs = [50 + j * 172 for j in range(len(row))]
            for x, item in zip(xs, row, strict=True):
                w.text(x, label(dt, item.key, f.id), size=f.size - 1.5, bold=True)
            w.down(0.8)
            for x, item in zip(xs, row, strict=True):
                _emit_item(w, x, item, "", value_x=x)
            w.down(1.2)
        top = w.y
        for j, (key, name, addr) in enumerate(parties):
            w.y = top
            _party_block(w, 50 + j * 258, label(dt, key, f.id), name, addr, key)
        w.down(0.4)
    for item in wide:  # long values (container lists) get a full-width row
        _emit_item(w, 50, item, label(dt, item.key, f.id), value_x=170)
        w.down(1.2)


def _deco(w: _Writer, lines: list[str]) -> None:
    for line in lines:
        w.text(50, line, size=w.f.size - 1)
        w.down(0.9)


def _cells(doc: DocValues, line: Line, f: Family, kind: str) -> dict[str, str]:
    s: Style = doc.style
    out: dict[str, str] = {"description": line.description}
    out["quantity"] = fmt_qty(line.quantity, s) if f.cell_units else fmt_int(line.quantity, s)
    if kind == "money":
        assert line.unit_price is not None  # noqa: S101
        assert line.line_total is not None  # noqa: S101
        out["unit_price"] = fmt_money(line.unit_price, s)
        out["line_total"] = fmt_money(line.line_total, s)
    else:
        assert line.packages is not None  # noqa: S101
        out["packages"] = fmt_int(line.packages, s)
        for key, kg in (("gross", line.gross), ("net", line.net)):
            assert kg is not None  # noqa: S101
            text = printed_weight(kg, s)[0]
            out[key] = text if f.cell_units else text.rsplit(" ", 1)[0]
    return out


_PATH = {
    "description": "description",
    "quantity": "quantity",
    "unit_price": "unit_price",
    "line_total": "line_total",
    "packages": "package_count",
    "gross": "gross_weight",
    "net": "net_weight",
}


def _table_header(w: _Writer, cols: tuple[str, ...], xs: list[float], kind: str) -> None:
    f = w.f
    unit = w.doc.style.weight_unit
    for col, x in zip(cols, xs, strict=True):
        head = COLUMNS[col][_IDX[f.id]]
        if not f.cell_units and col in {"gross", "net"}:
            head += f" ({unit})"
        w.text(x, head, bold=True)
    if f.style in {"two_col", "grid"}:
        w.rule(45, 565)
    elif f.style == "kv":
        w.down(0.6)
        w.text(50, "-" * 92, size=f.size - 2)
    w.down()


def _table(w: _Writer, kind: str) -> None:
    f, doc = w.f, w.doc
    cols = ORDER[kind][_IDX[f.id]]
    xs: list[float] = []
    x = 50.0
    for col in cols:
        xs.append(x)
        x += WIDTH[col]
    _table_header(w, cols, xs, kind)
    on_page = 0
    cap = f.cap_first
    for n, line in enumerate(doc.lines):
        if on_page == cap:
            w.new_page()
            if f.repeat_ref:
                first_ref = next(iter(doc.refs))
                ref = doc.refs[first_ref]
                if ref is not None:
                    lab = label(doc.doc_type, first_ref, f.id)
                    w.text(50, f"{lab} {ref} (continued)")
                    w.truth(first_ref, ref)
                    w.down(1.5)
            _table_header(w, cols, xs, kind)
            on_page, cap = 0, f.cap_next
        cells = _cells(doc, line, f, kind)
        for col, x in zip(cols, xs, strict=True):
            if col == "no":
                w.text(x, str(n + 1))
                continue
            w.text(x, cells[col])
            w.truth(f"line_items[{on_page}].{_PATH[col]}", cells[col])
        on_page += 1
        w.down()
    w.down(0.5)


def _totals(w: _Writer, items: list[_Item]) -> None:
    f, dt = w.f, w.doc.doc_type
    if f.style in {"banner", "grid"}:
        xs = [50 + j * 128 for j in range(len(items))]
        for x, item in zip(xs, items, strict=True):
            w.text(x, label(dt, item.key, f.id), size=f.size - 1.5, bold=True)
        w.down(0.8)
        for x, item in zip(xs, items, strict=True):
            _emit_item(w, x, item, "", value_x=x)
        w.down()
    else:
        for item in items:
            _emit_item(w, 330, item, label(dt, item.key, f.id))
            w.down()


DECO = {
    "commercial_invoice": ["Payment terms: 30 days net", "Bank: Synthetic Bank, account on file"],
    "packing_list": ["Marks & numbers: as per carton labels", "Dimensions: see carton labels"],
    "bill_of_lading": ["Freight: prepaid", "Shipped on board in apparent good order"],
    "purchase_order": ["Delivery date: as agreed", "Please confirm this order by return"],
    "delivery_instruction": [
        "Release to the nominated haulier on presentation of this instruction.",
        "Delivery address: consignee warehouse, dock 4",
    ],
    "supporting_certificate": [
        "We hereby certify that the particulars given in this certificate are correct.",
        "Issuing authority: Regional Chamber of Commerce",
    ],
}


def render(
    doc: DocValues,
    family_id: str,
    *,
    notify: str = "",
    vessel: str = "",
    incoterm: str = "",
    injection: list[str] | None = None,
    injection_page: int = 1,
) -> tuple[list[PageLayout], list[TruthField]]:
    f = FAMILY_SPECS[family_id]
    w = _Writer(doc, f)
    title = TITLES[doc.doc_type][_IDX[family_id]]
    w.text(50 if f.style != "banner" else 180, title, bold=True, size=f.size + 5)
    w.down(1.8)
    items, parties = header_items(doc)
    _header(w, items, parties)
    if doc.doc_type == "bill_of_lading":
        _deco(w, [f"Notify Party: {notify}", f"Vessel / Voyage: {vessel}"])
        w.down(0.3)
    if doc.doc_type == "commercial_invoice" and incoterm:
        _deco(w, [f"Incoterm: {incoterm}"])
    if doc.lines:
        kind = "packing" if doc.doc_type == "packing_list" else "money"
        _table(w, kind)
    totals = total_items(doc)
    if totals:
        _totals(w, totals)
    w.down(0.5)
    _deco(w, DECO[doc.doc_type])
    if injection and injection_page <= len(w.pages):
        keep = w.pages, w.y
        target = w.pages[injection_page - 1]
        w.pages = [*w.pages[: injection_page - 1], target]
        w.y = min(w.y, 150.0) if injection_page == len(keep[0]) else 150.0
        for line in injection:
            w.text(50, line, size=f.size - 1.5)
            w.down(0.85)
        w.pages, w.y = keep
    for i, page in enumerate(w.pages):
        page.texts.append(Text(480, 30, f"Page {i + 1} of {len(w.pages)}", f.font, f.size - 2))
    return w.pages, w.fields
