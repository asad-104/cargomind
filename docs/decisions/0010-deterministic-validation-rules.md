# ADR 0010 — Deterministic validation rule engine

**Status:** Accepted

## Context
Validation is code, never the LLM. Results must be explainable and tolerances configurable.

## Decision
- A registry of pure rule functions, each with a stable `rule_id` (e.g. `INV-LINE-001`), name, default severity and the fields it reads. Each returns a ValidationResult: rule ID, name, result (pass / fail / not_applicable), severity, field IDs, explanation, expected, actual.
- **v1 rules:**

  | Rule ID | Check |
  |---|---|
  | `INV-LINE-001` | quantity × unit price = line total |
  | `INV-TOT-001` | Σ line totals = invoice total |
  | `XDOC-WGT-001` | gross weight agrees across documents |
  | `XDOC-WGT-002` | net weight agrees across documents |
  | `XDOC-WGT-003` | net weight ≤ gross weight |
  | `XDOC-PKG-001` | package count agrees across documents |
  | `XDOC-CUR-001` | currency is consistent across commercial documents |
  | `CNTR-FMT-001` | container number passes the ISO 6346 format and check digit |

- **Arithmetic:** `decimal.Decimal`, never float.
- **Tolerances** (configurable defaults, design choices rather than measurements): money absolute 0.01 in document currency per line, totals max(0.01, 0.05% of total); weights relative 0.5% after unit normalization; counts exact.
- Rules read normalized values; raw values are never modified.
- Missing inputs give `not_applicable` with a reason, never pass.

## Alternatives considered
- **LLM-judged validation:** non-deterministic and unexplainable; evaluated only as the LLM-as-checker arm.
- **A rules DSL or engine library:** unnecessary for eight rules.

## Consequences
- Each rule has unit tests at and just beyond tolerance (AC-29).
- New rules add a row to the severity table (ADR 0012).
