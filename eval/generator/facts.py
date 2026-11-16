"""Random but seeded shipment facts, and the consistent documents built from them."""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from eval.generator.values import DocValues, Line, Party, Place, Style, iso6346_check_digit

_FIRST = [
    "Aster",
    "Bellwood",
    "Corvane",
    "Dunmore",
    "Elstree",
    "Fairhaven",
    "Glenrock",
    "Harlow",
    "Ivory Coast",
    "Juniper",
    "Kestrel",
    "Larkspur",
    "Marrow",
    "Northgate",
    "Oakridge",
    "Pinecrest",
    "Quayside",
    "Redfern",
    "Silverline",
    "Tidewater",
    "Umber",
    "Valemont",
    "Westbrook",
    "Yarrow",
    "Zephyr",
    "Ashgrove",
    "Brightwater",
    "Coldharbour",
]
_SECOND = [
    "Trading",
    "Industrial",
    "Components",
    "Supply",
    "Manufacturing",
    "Logistics",
    "Imports",
    "Hardware",
    "Textiles",
    "Distribution",
    "Engineering",
    "Commerce",
]
_SUFFIX = ["Ltd", "GmbH", "Co., Ltd", "Inc", "B.V.", "S.A.", "Pte Ltd", "LLC", "S.r.l."]
_STREETS = [
    "Harbour Road",
    "Industrial Park Ave",
    "Canal Street",
    "Station Lane",
    "Dock Road",
    "Market Square",
    "Riverside Drive",
    "Commerce Way",
    "Mill Street",
    "Quay Street",
]
PORTS = [
    "Shanghai, China",
    "Ningbo, China",
    "Shenzhen, China",
    "Busan, South Korea",
    "Singapore",
    "Ho Chi Minh City, Vietnam",
    "Chennai, India",
    "Rotterdam, Netherlands",
    "Hamburg, Germany",
    "Antwerp, Belgium",
    "Felixstowe, United Kingdom",
    "Valencia, Spain",
    "Los Angeles, USA",
    "Savannah, USA",
    "Gdansk, Poland",
]
_PRODUCTS = [
    "Steel hex bolt M8 x 40",
    "Zinc washer 10 mm",
    "Hinge assembly 40 mm",
    "Rubber gasket 25 mm",
    "Ball bearing 6204",
    "LED panel 600 x 600",
    "Cotton T-shirt, navy",
    "Ceramic mug 350 ml",
    "Aluminium profile 2 m",
    "PVC pipe 32 mm",
    "Cable tie 200 mm",
    "Hydraulic hose 1/2 in",
    "Wooden pallet 1200 x 800",
    "Copper wire 2.5 mm2",
    "Glass jar 500 ml",
    "Brass valve 3/4 in",
    "Nylon rope 12 mm",
    "Polyester fabric roll",
    "Safety gloves, size L",
    "Power adapter 12 V",
    "Stainless sink 50 cm",
    "Garden hose 15 m",
    "Desk lamp, black",
    "Plastic crate 40 L",
    "Spring clip 30 mm",
    "Rivet 4 x 10",
    "Gear motor 24 V",
    "Solar cell 5 W",
]
_OWNERS = ["MSCU", "MAEU", "CMAU", "HLXU", "OOLU", "TGHU", "SEGU", "TCNU", "CSQU", "GESU"]
CURRENCIES = [("USD", 0.6), ("EUR", 0.25), ("GBP", 0.15)]


def party(rng: random.Random, taken: set[str]) -> Party:
    while True:
        name = f"{rng.choice(_FIRST)} {rng.choice(_SECOND)} {rng.choice(_SUFFIX)}"
        if name not in taken:
            taken.add(name)
            break
    street = f"{rng.randint(2, 480)} {rng.choice(_STREETS)}"
    city = rng.choice(PORTS).split(",")[0]
    return Party(name.casefold(), name, (street, f"{city} {rng.randint(1000, 99999)}"))


def container(rng: random.Random) -> str:
    first = f"{rng.choice(_OWNERS)}{rng.randint(0, 999999):06d}"
    return first + str(iso6346_check_digit(first))


@dataclass
class Facts:
    shipper: Party
    consignee: Party
    notify: Party
    origin: Place
    destination: Place
    currency: str
    po: str
    invoice_no: str
    pl_no: str
    bl_no: str
    di_ref: str
    cert_no: str
    invoice_date: date
    order_date: date
    lines: list[Line]
    containers: list[str]
    vessel: str
    voyage: str
    incoterm: str


def facts(rng: random.Random, n_lines: int) -> Facts:
    taken: set[str] = set()
    shipper, consignee, notify = party(rng, taken), party(rng, taken), party(rng, taken)
    origin_name, dest_name = rng.sample(PORTS, 2)
    r = rng.random()
    currency = "USD" if r < 0.6 else ("EUR" if r < 0.85 else "GBP")
    products = (
        rng.sample(_PRODUCTS, n_lines)
        if n_lines <= len(_PRODUCTS)
        else [rng.choice(_PRODUCTS) + f" (lot {i + 1})" for i in range(n_lines)]
    )
    lines = []
    for desc in products:
        qty = rng.choice([rng.randint(10, 200), rng.randint(200, 2400)])
        price = Decimal(rng.randint(35, 25000)) / 100
        per_pkg = rng.choice([10, 12, 20, 24, 25, 50, 100])
        packages = max(1, -(-qty // per_pkg))
        unit_kg = Decimal(rng.randint(5, 400)) / 100
        net = (unit_kg * qty).quantize(Decimal("0.1"))
        gross = net + (Decimal(rng.randint(5, 30)) / 10 * packages).quantize(Decimal("0.1"))
        lines.append(Line(desc, qty, price, price * qty, packages, gross, net))
    inv_date = date(2026, 1, 5) + timedelta(days=rng.randint(0, 300))
    return Facts(
        shipper=shipper,
        consignee=consignee,
        notify=notify,
        origin=Place(origin_name.casefold(), origin_name),
        destination=Place(dest_name.casefold(), dest_name),
        currency=currency,
        po=f"PO-{rng.randint(10000, 99999)}",
        invoice_no=f"INV-2026-{rng.randint(1000, 9999)}",
        pl_no=f"PL-{rng.randint(1000, 9999)}",
        bl_no=f"BL{rng.choice(['SHA', 'NGB', 'RTM', 'HAM', 'SIN'])}{rng.randint(100000, 999999)}",
        di_ref=f"DI-{rng.randint(1000, 9999)}",
        cert_no=f"CO-2026-{rng.randint(1000, 9999)}",
        invoice_date=inv_date,
        order_date=inv_date - timedelta(days=rng.randint(5, 40)),
        lines=lines,
        containers=[container(rng) for _ in range(rng.choice([1, 1, 2, 2, 3]))],
        vessel=f"MV {rng.choice(_FIRST)} {rng.choice(['Star', 'Spirit', 'Express', 'Trader'])}",
        voyage=f"{rng.randint(100, 999)}{rng.choice('EWNS')}",
        incoterm=rng.choice(["FOB", "CIF", "EXW", "DAP", "CFR"]),
    )


def documents(f: Facts, kinds: list[str]) -> list[DocValues]:
    """Consistent documents (no discrepancies) for the requested document types."""
    qty = sum(line.quantity for line in f.lines)
    pkgs = sum(line.packages or 0 for line in f.lines)
    gross = sum((line.gross or Decimal(0) for line in f.lines), Decimal(0))
    net = sum((line.net or Decimal(0) for line in f.lines), Decimal(0))
    amount = sum((line.line_total or Decimal(0) for line in f.lines), Decimal(0))
    out: list[DocValues] = []
    for i, kind in enumerate(kinds):
        d = DocValues(doc_id=f"doc{i + 1}", doc_type=kind, style=Style())
        if kind == "commercial_invoice":
            d.refs = {"invoice_number": f.invoice_no, "po_number": f.po}
            d.parties = {"shipper": f.shipper, "consignee": f.consignee}
            d.places = {"origin": f.origin, "destination": f.destination}
            d.currency, d.amount, d.total_quantity = f.currency, amount, qty
            d.package_count, d.gross_kg, d.net_kg = pkgs, gross, net
            d.containers, d.doc_date = list(f.containers), f.invoice_date
            d.lines = [replace(x, packages=None, gross=None, net=None) for x in f.lines]
        elif kind == "packing_list":
            d.refs = {
                "packing_list_number": f.pl_no,
                "invoice_number": f.invoice_no,
                "po_number": f.po,
            }
            d.parties = {"shipper": f.shipper, "consignee": f.consignee}
            d.places = {"origin": f.origin, "destination": f.destination}
            d.total_quantity, d.package_count, d.gross_kg, d.net_kg = qty, pkgs, gross, net
            d.containers = list(f.containers)
            d.lines = [replace(x, unit_price=None, line_total=None) for x in f.lines]
        elif kind == "bill_of_lading":
            d.refs = {"bl_number": f.bl_no, "po_number": f.po}
            d.parties = {"shipper": f.shipper, "consignee": f.consignee}
            d.places = {"origin": f.origin, "destination": f.destination}
            d.package_count, d.gross_kg, d.net_kg = pkgs, gross, net
            d.containers = list(f.containers)
        elif kind == "purchase_order":
            d.refs = {"po_number": f.po}
            d.parties = {"shipper": f.shipper, "consignee": f.consignee}
            d.currency, d.amount, d.total_quantity = f.currency, amount, qty
            d.doc_date = f.order_date
            d.lines = [replace(x, packages=None, gross=None, net=None) for x in f.lines]
        elif kind == "delivery_instruction":
            d.refs = {"reference_number": f.di_ref, "po_number": f.po}
            d.parties = {"consignee": f.consignee}
            d.places = {"destination": f.destination}
            d.package_count, d.containers = pkgs, list(f.containers)
        elif kind == "supporting_certificate":
            d.refs = {"certificate_number": f.cert_no, "po_number": f.po}
            d.parties = {"shipper": f.shipper, "consignee": f.consignee}
            d.places = {"origin": f.origin, "destination": f.destination}
        out.append(d)
    return out
