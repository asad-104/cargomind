# ADR 0011 — Cross-document reconciliation

**Status:** Accepted

## Context
The same fact (e.g. package count) appears on several documents of one shipment. Unrelated fields must never be compared, and conflicts must never be resolved silently.

## Decision
- A static **field map** lists the comparable canonical fields and the document types that carry them. v1 fields: PO number, consignee, shipper, currency, total quantity, package count, gross weight, net weight, container numbers, ports of loading/discharge, Incoterm.
- Each mapped pair of documents produces one ReconciliationResult with exactly one status:
  - **Match:** equal after normalization, within tolerance.
  - **Mismatch:** both present and different. Both values are kept, and neither is chosen.
  - **Missing value:** present in one, absent in the other.
  - **Not comparable:** incompatible units or formats with no defined conversion.
  - **Needs review:** at least one value is `uncertain` (ADR 0009) or not human-confirmed after a correction conflict.
- Human-confirmed values are used as-is in comparisons and marked as such.
- Reconciliation never writes a shipment-level "chosen" value.

## Alternatives considered
- **Comparing all fields with similar names:** risks comparing unrelated fields.
- **Majority vote across documents:** silently picks a value.
- **Fuzzy matching for parties by default:** hides real discrepancies; v1 uses normalized exact match, so near-matches become Mismatch for a human to judge.

## Consequences
- Predictable, explainable output.
- Party-name variants (e.g. "Ltd" vs "Limited") produce Mismatch until a documented normalization rule is added.
