# ADR 0010 — Deterministic validation rule engine

**Status:** Accepted; superseded in part by ADR 0035 (2026-11-18): a rule that aggregates across pages (INV-TOT-001) is `not_applicable` ("page N extraction failed") when a page of the document failed
**Revised:** 2026-11-09 (Phase 1 revisions, before implementation): cross-document checks moved to reconciliation (ADR 0011); `XDOC-WGT-003` renamed `DOC-WGT-001`; `INV-TOT-001` tolerance changed.

## Context
Validation is code, never the LLM. Results must be explainable and tolerances configurable. Cross-document equality checks (weights, package count, currency) were first listed both here and in reconciliation, so one discrepancy could have produced two exceptions.

## Decision
- A registry of pure rule functions, each with a stable `rule_id` (e.g. `INV-LINE-001`), name, default severity and the fields it reads. Each returns a ValidationResult: rule ID, name, result (pass / fail / not_applicable), severity, field IDs, explanation, expected, actual.
- **Ownership:** validation owns only arithmetic, format and within-document logic. **All cross-document equality checks belong to reconciliation (ADR 0011).** This gives each discrepancy exactly one owner, so it produces exactly one exception, never one from each stage.
- **v1 rules:**

  | Rule ID | Check | Scope |
  |---|---|---|
  | `INV-LINE-001` | quantity × unit price = line total | per invoice line |
  | `INV-TOT-001` | Σ line totals = invoice total | per invoice |
  | `DOC-WGT-001` | net weight ≤ gross weight (renamed from `XDOC-WGT-003`) | per document |
  | `CNTR-FMT-001` | container number passes the ISO 6346 format and check digit | per container number |

  Removed from validation (now reconciliation fields in ADR 0011): `XDOC-WGT-001` (gross weight), `XDOC-WGT-002` (net weight), `XDOC-PKG-001` (package count), `XDOC-CUR-001` (currency).
- **Arithmetic:** `decimal.Decimal`, never float.
- **Tolerances** (configurable defaults; design choices rather than measurements):
  - `INV-LINE-001`: absolute 0.01 in document currency per line.
  - `INV-TOT-001`: absolute 0.01 × number of line items. This covers per-line rounding accumulation only.
  - `DOC-WGT-001`: no tolerance, compared after unit normalization within the document.
  - `CNTR-FMT-001`: exact.
- Rules read normalized values; raw values are never modified.
- Missing inputs give `not_applicable` with a reason, never pass.

## Alternatives considered
- **LLM-judged validation:** non-deterministic and unexplainable; evaluated only as the LLM-as-checker arm.
- **A rules DSL or engine library:** unnecessary for four rules.
- **Keeping cross-document checks in both validation and reconciliation:** duplicate exceptions for one discrepancy, and ambiguous ownership for the F1 mapping.
- **Relative tolerance on invoice totals (e.g. 0.05%):** would hide real errors on large invoices. Rounding accumulation scales with line count, not with the amount.

## Consequences
- Each rule has unit tests at and just beyond tolerance (AC-29).
- New rules add a row to the severity table (ADR 0012).
- Ablation A−V (no deterministic validation) now removes only within-document arithmetic and format checks. Cross-document checks remain active through reconciliation.
