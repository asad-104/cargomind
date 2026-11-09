# ADR 0014 — Bounded agentic workflow

**Status:** Accepted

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
- **Escalation:** budget exhausted, timeouts, or persistent invalid output mark the page `extraction_failed` and create a Needs review item. No value is guessed.
- **No capabilities beyond text-in / JSON-out:** no tools, no function calling, no file or network access, no status changes.

## Alternatives considered
- **Free-running agent with tools:** unbounded cost and behaviour; violates the rules.
- **No retries:** more failures from recoverable formatting errors; kept as ablation A−R.

## Consequences
- Worst-case calls per shipment are computable in advance, which feeds the evaluation estimate.
- Some pages fail closed and need human input.
