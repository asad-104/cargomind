# ADR 0012 — Exception severity rules and lifecycle

**Status:** Accepted

## Context
Discrepancies need a documented severity and a reviewable lifecycle. No automated step may resolve them.

## Decision
- One ShipmentException per failed ValidationResult and per Mismatch or Missing value ReconciliationResult, linked to its source. Duplicates are prevented by a unique constraint on the source.
- **Severity table** (v1 defaults; each row has a test, spec AC-36):

  | Condition | Severity |
  |---|---|
  | `XDOC-CUR-001` fail (currency inconsistency) | Critical |
  | Container number mismatch across documents | Critical |
  | `INV-TOT-001` fail | High |
  | `CNTR-FMT-001` fail | High |
  | `XDOC-PKG-001` fail / package count Mismatch | High |
  | `XDOC-WGT-003` fail (net > gross) | High |
  | PO number Mismatch | High |
  | Weight Mismatch with relative difference > 5% | High |
  | Weight Mismatch with relative difference ≤ 5% (beyond tolerance) | Medium |
  | `INV-LINE-001` fail | Medium |
  | Consignee / shipper Mismatch | Medium |
  | Missing value for a field marked required for that document type | Medium |
  | Ports or Incoterm Mismatch | Medium |
  | Missing value for an optional field | Low |
  | Needs review (uncertain value only) | Low |

- **Lifecycle:** Open → In review → Resolved or Dismissed; Resolved or Dismissed → Open only with a note. Every change records the reviewer name, a timestamp and an audit event. No automated step sets Resolved or Dismissed.

## Alternatives considered
- **Model-assigned severity:** non-deterministic.
- **A single severity level:** no prioritisation.

## Consequences
- Severity is reproducible and reviewable. Changing the table needs a new ADR and, after freeze, a deviation log entry.
