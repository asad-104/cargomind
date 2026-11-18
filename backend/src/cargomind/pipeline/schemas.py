"""Extraction schemas per document type (ADR 0008), exported as JSON Schema.

Every field is required in the schema and nullable: the model must answer each
field explicitly, with `null` when the value is not on the page. Each value
carries the verbatim source excerpt it was read from. Unknown keys are rejected
(`additionalProperties: false`), so output such as `"status": "approved"` makes
the response invalid.

Field names that equal a canonical reconciliation field (ADR 0011) are used
as-is by reconciliation: origin, destination, po_number, invoice_number, currency,
gross_weight, net_weight, package_count, total_quantity, container_numbers. Parties
(shipper, consignee) are objects with `name` and `address`; reconciliation reads
`shipper.name` and `consignee.name` only.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from cargomind.pipeline.types import DocType

#: schema-v2 (after dev pass 1, B3): shipper and consignee are split into name and address.
SCHEMA_VERSION = "schema-v2"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Value(_Strict):
    """A value as printed on the page, with the exact text it was read from."""

    value: str | None = Field(description="The value exactly as printed, or null if absent.")
    excerpt: str | None = Field(
        description="Verbatim text from the page containing the value, or null if absent."
    )


class Party(_Strict):
    """A party block split into its name and the rest of its address (schema-v2).
    Only the name is reconciled across documents; the address is extracted and shown."""

    name: Value = Field(description="The party's name only, as printed.")
    address: Value = Field(
        description="The rest of the party block (street, city, postal code), as printed."
    )


class InvoiceLine(_Strict):
    description: Value
    quantity: Value
    unit_price: Value
    line_total: Value


class PackingLine(_Strict):
    description: Value
    quantity: Value
    package_count: Value
    gross_weight: Value
    net_weight: Value


class OrderLine(_Strict):
    description: Value
    quantity: Value
    unit_price: Value
    line_total: Value


class CommercialInvoicePage(_Strict):
    invoice_number: Value
    invoice_date: Value
    po_number: Value
    shipper: Party
    consignee: Party
    origin: Value
    destination: Value
    currency: Value
    invoice_total: Value
    total_quantity: Value
    package_count: Value
    gross_weight: Value
    net_weight: Value
    container_numbers: list[Value]
    line_items: list[InvoiceLine]


class PackingListPage(_Strict):
    packing_list_number: Value
    invoice_number: Value
    po_number: Value
    shipper: Party
    consignee: Party
    origin: Value
    destination: Value
    total_quantity: Value
    package_count: Value
    gross_weight: Value
    net_weight: Value
    container_numbers: list[Value]
    line_items: list[PackingLine]


class BillOfLadingPage(_Strict):
    bl_number: Value
    po_number: Value
    shipper: Party
    consignee: Party
    origin: Value = Field(description="Port or place of loading.")
    destination: Value = Field(description="Port or place of discharge.")
    package_count: Value
    gross_weight: Value
    net_weight: Value
    container_numbers: list[Value]


class PurchaseOrderPage(_Strict):
    po_number: Value
    order_date: Value
    shipper: Party = Field(description="Seller / vendor.")
    consignee: Party = Field(description="Buyer / ship-to party.")
    currency: Value
    total_amount: Value
    total_quantity: Value
    line_items: list[OrderLine]


class DeliveryInstructionPage(_Strict):
    reference_number: Value
    po_number: Value
    consignee: Party
    destination: Value
    package_count: Value
    container_numbers: list[Value]


class SupportingCertificatePage(_Strict):
    certificate_number: Value
    po_number: Value
    shipper: Party
    consignee: Party
    origin: Value
    destination: Value


PAGE_SCHEMAS: dict[DocType, type[_Strict]] = {
    DocType.commercial_invoice: CommercialInvoicePage,
    DocType.packing_list: PackingListPage,
    DocType.bill_of_lading: BillOfLadingPage,
    DocType.purchase_order: PurchaseOrderPage,
    DocType.delivery_instruction: DeliveryInstructionPage,
    DocType.supporting_certificate: SupportingCertificatePage,
}

EXTRACTABLE_TYPES = frozenset(PAGE_SCHEMAS)


class ClassifiableType(StrEnum):
    commercial_invoice = DocType.commercial_invoice.value
    packing_list = DocType.packing_list.value
    bill_of_lading = DocType.bill_of_lading.value
    purchase_order = DocType.purchase_order.value
    delivery_instruction = DocType.delivery_instruction.value
    supporting_certificate = DocType.supporting_certificate.value
    other_unknown = DocType.other_unknown.value


class ClassificationAnswer(_Strict):
    doc_type: ClassifiableType


def schema_name(doc_type: DocType) -> str:
    return f"{doc_type.value}_page"


def json_schema(model: type[BaseModel]) -> dict[str, Any]:
    return model.model_json_schema()


#: Field kinds drive normalization (normalization.py) and validation.
FIELD_KINDS: dict[str, str] = {
    "invoice_total": "money",
    "total_amount": "money",
    "unit_price": "money",
    "line_total": "money",
    "gross_weight": "weight",
    "net_weight": "weight",
    "package_count": "count",
    "quantity": "quantity",
    "total_quantity": "quantity",
    "invoice_date": "date",
    "order_date": "date",
    "currency": "currency",
    "container_numbers": "container",
    "invoice_number": "reference",
    "po_number": "reference",
    "packing_list_number": "reference",
    "bl_number": "reference",
    "reference_number": "reference",
    "certificate_number": "reference",
    "shipper": "party",  # legacy schema-v1 path
    "consignee": "party",  # legacy schema-v1 path
    "origin": "place",
    "destination": "place",
    "description": "text",
}


#: Kinds of party sub-fields (schema-v2): the name is a party; the address is free text.
PATH_KINDS: dict[str, str] = {
    "shipper.name": "party",
    "consignee.name": "party",
    "shipper.address": "address",
    "consignee.address": "address",
}


def field_kind(field_path: str) -> str:
    """Kind of a field path such as `line_items[2].unit_price` or `container_numbers[0]`."""
    if field_path in PATH_KINDS:
        return PATH_KINDS[field_path]
    leaf = field_path.split(".")[-1].split("[")[0]
    return FIELD_KINDS.get(leaf, "text")
