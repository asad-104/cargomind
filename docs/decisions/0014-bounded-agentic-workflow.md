# ADR 0014 — Bounded agentic workflow

**Status:** Accepted; superseded in part by ADR 0034 (2026-11-18): requests ending in 5xx or timeout without output do not count against budgets; the job pauses with `model_unavailable` (B2)
**Revised:** 2026-11-09 (last in-place edit, before Phase 2 implementation): `extraction_failed` pages create a Medium-severity ShipmentException. From now on, changes to accepted ADRs require a new superseding ADR.

## Context
Model use must be bounded: fixed budgets, bounded retries, timeouts, escalation to a human. The model may not invent data, execute code, modify files, approve discrepancies, transact externally or loop indefinitely.

## Decision
- **Agentic parts:** fallback classification, and per-page extraction with retry on schema failure. Everything else is deterministic (map in `docs/architecture.md` §6).
- **Budgets** (defaults; design choices, not measurements):
  - classification: 1 call per document
  - extraction: 3 attempts per page
  - calls per document: 3 × pages + 1, hard cap 40
  - per-request timeout: `MODEL_TIMEOUT_SECONDS`
  - monthly token budget (ADR 0006)
- A pure `pipeline.budget` policy decides "may call?" from counters. Services consult it before every call.
- **Escalation:** if a budget is exhausted, a request times out, or output stays invalid, the page is marked `extraction_failed`. Each such page creates one ShipmentException with severity **Medium** (ADR 0012, spec AC-69), which blocks approval until closed. These exceptions are not predictions for the evaluation metric. No value is guessed.
- **No capabilities beyond text-in / JSON-out:** no tools, no function calling, no file or network access, no status changes.

## Alternatives considered
- **Free-running agent with tools:** unbounded cost and behaviour; violates the rules.
- **No retries:** more failures from recoverable formatting errors; kept as ablation A−R.
- **Failed pages flagged without an exception:** a failed page could pass approval unseen.

## Consequences
- Worst-case calls per shipment are computable in advance, which feeds the evaluation estimate.
- Some pages fail closed and need human input.
