# ADR 0011 — Cross-document reconciliation

**Status:** Accepted; superseded in part by ADR 0034 (2026-11-18): Missing value only for required fields, failed pages are Not comparable, parties reconciled on name only, places as port and country (B1, B3, B4)
**Revised:** 2026-11-09 (Phase 1 revisions, before implementation): reconciliation now owns all cross-document equality checks; field map extended; Incoterm removed; Needs review results raise exceptions.

## Context
The same fact (e.g. package count) appears on several documents of one shipment. Unrelated fields must never be compared, and conflicts must never be resolved silently.

## Decision
- **Ownership:** reconciliation owns **all** cross-document equality checks. Validation (ADR 0010) owns only arithmetic, format and within-document logic. One owner per discrepancy means no duplicate exceptions.
- A static **field map** lists the comparable canonical fields, the document types that carry them, and their comparison rule. v1 fields:

  | Canonical field | Comparison (default tolerance) |
  |---|---|
  | Gross weight | relative 0.5% after unit normalization (moved from ADR 0010) |
  | Net weight | relative 0.5% after unit normalization (moved from ADR 0010) |
  | Package count | exact |
  | Total quantity | exact, after unit normalization |
  | Currency | exact ISO 4217 code |
  | Container numbers | exact set equality after normalization (uppercase, no spaces) |
  | PO number and other references | exact after normalization (trim, case-fold, strip separators) |
  | Shipper | normalized exact match |
  | Consignee | normalized exact match |
  | Origin (port/place of loading) | normalized exact match |
  | Destination (port/place of discharge) | normalized exact match |

  The field map, with the document types per field, is frozen with the evaluation pre-registration.
- Each mapped pair of documents produces one ReconciliationResult with exactly one status:
  - **Match:** equal after normalization, within tolerance.
  - **Mismatch:** both present and different beyond tolerance. Both values are kept, and neither is chosen.
  - **Missing value:** present in one, absent in the other.
  - **Not comparable:** incompatible units or formats with no defined conversion.
  - **Needs review:** at least one value is `uncertain` (ADR 0009) or not human-confirmed after a correction conflict.
- Mismatch, Missing value and Needs review results each create one ShipmentException (ADR 0012). Needs review exceptions have severity Low.
- Human-confirmed values are used as-is in comparisons and marked as such.
- Reconciliation never writes a shipment-level "chosen" value.

## Alternatives considered
- **Comparing all fields with similar names:** risks comparing unrelated fields.
- **Majority vote across documents:** silently picks a value.
- **Fuzzy matching for parties by default:** hides real discrepancies; v1 uses normalized exact match, so near-matches become Mismatch for a human to judge.
- **Cross-document checks as validation rules:** duplicated ownership (see ADR 0010).

## Consequences
- Predictable, explainable output.
- Party-name variants (e.g. "Ltd" vs "Limited") produce Mismatch until a documented normalization rule is added.
- Routing uncertain values to Needs review instead of Mismatch trades recall for safety. This is reported in the evaluation together with the review rate.
