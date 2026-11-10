# ADR 0012 — Exception severity rules and lifecycle

**Status:** Accepted; lifecycle superseded in part by ADR 0025 (exceptions whose source no longer holds)
**Revised:** 2026-11-09 (Phase 1 revisions, before implementation): cross-document rows keyed to reconciliation results; Needs review and human-conflict exceptions added; Incoterm removed; dismissal requires a reason.
**Revised:** 2026-11-09 (last in-place edit, before Phase 2 implementation): Total quantity severity confirmed; `extraction_failed` row added. Further changes require a superseding ADR.

## Context
Discrepancies need a documented severity and a reviewable lifecycle. No automated step may resolve them.

## Decision
- **One ShipmentException is created for each of these sources, and linked to it:**
  - each failed ValidationResult
  - each ReconciliationResult with status Mismatch, Missing value or Needs review
  - each AI proposal that conflicts with a human-confirmed value (AC-40)
  - each page that ends in `extraction_failed` (ADR 0014, AC-69)

  Duplicates are prevented by a unique constraint on the source.
- **Severity table** (v1 defaults; each row has a test, spec AC-36). Cross-document rows are keyed to reconciliation results (ADR 0011); within-document rows are keyed to validation rules (ADR 0010).

  | Source | Condition | Severity |
  |---|---|---|
  | Reconciliation | Currency Mismatch | Critical |
  | Reconciliation | Container numbers Mismatch | Critical |
  | Validation | `INV-TOT-001` fail | High |
  | Validation | `CNTR-FMT-001` fail | High |
  | Reconciliation | Package count Mismatch | High |
  | Validation | `DOC-WGT-001` fail (net > gross) | High |
  | Reconciliation | PO number / other reference Mismatch | High |
  | Reconciliation | Gross or net weight Mismatch, relative difference > 5% | High |
  | Reconciliation | Gross or net weight Mismatch, relative difference ≤ 5% (beyond tolerance) | Medium |
  | Reconciliation | Total quantity Mismatch | High |
  | Validation | `INV-LINE-001` fail | Medium |
  | Extraction | Page ended in `extraction_failed` (ADR 0014) | Medium |
  | Reconciliation | Shipper / consignee Mismatch | Medium |
  | Reconciliation | Missing value for a field marked required for that document type | Medium |
  | Reconciliation | Origin / destination Mismatch | Medium |
  | Reconciliation | Missing value for an optional field | Low |
  | Reconciliation | Needs review | Low |
  | Review | AI proposal conflicting with a human-confirmed value | Low |

  "Ports" in earlier drafts means origin/destination. Incoterm is not in the v1 field set.
- **Lifecycle:** Open → In review → Resolved or Dismissed; Resolved or Dismissed → Open only with a note.
  - Setting Dismissed requires a non-empty reason, otherwise HTTP 422.
  - Every change records the reviewer name, a timestamp and an audit event.
  - Resolved and Dismissed count as closed.
  - No automated step sets Resolved or Dismissed.

## Alternatives considered
- **Model-assigned severity:** non-deterministic.
- **A single severity level:** no prioritisation.
- **Not raising exceptions for Needs review:** uncertain values could pass approval unseen.

## Consequences
- Severity is reproducible and reviewable. Changing the table needs a new ADR and, after freeze, a deviation log entry.
- Needs review, human-conflict and extraction-failure exceptions block approval until closed (AC-41), but are not predictions for the evaluation metric.
