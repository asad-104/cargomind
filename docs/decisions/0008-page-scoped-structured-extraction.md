# ADR 0008 — Classification, page-scoped structured extraction and malformed output

**Status:** Accepted. Repair allowlist (Malformed output, item 3) superseded by ADR 0029. Item 2 superseded in part by ADR 0035 (2026-11-18): an answer cut off at the output-token limit is never accepted and not retried with the same settings.

## Context
Provenance must be page-scoped. Model output can be malformed. Classification should avoid model calls when cues suffice.

## Decision
- **Classification:** a deterministic rule classifier scores keyword and layout cues per document type (e.g. "BILL OF LADING", "SHIPPER", "PORT OF LOADING"). If the top score is below the threshold or within a margin of the second, it returns `inconclusive`, and only then is the model asked for one of the seven types (max 1 call). `classification_method` records `rule` or `model`.
- **Extraction:** one Pydantic schema per document type, exported as JSON Schema and sent as structured output. One request covers one page (or one section) of one document. Each field in the schema carries `value`, `source_excerpt` and `page_number`.
- **Prompt templates** are versioned files (`prompt_version` recorded per field). Document text sits inside a delimited data block (ADR 0015).
- **Malformed output:**
  1. Parse and validate against the schema.
  2. If invalid, retry with the validation errors appended, at most `max_retries` *(default 2)*.
  3. Repairs are limited to a syntactic allowlist (strip code fences, trailing commas). Repairs are recorded and never change values.
  4. Still invalid: the page is `extraction_failed` with the errors stored and escalated to review. Nothing invalid is stored.

## Alternatives considered
- **Whole-document prompts:** fewer calls, weaker provenance; kept as an evaluation ablation (A−P).
- **Free-text output plus regex parsing:** fragile and unverifiable.
- **Model-first classification:** wastes calls on obvious documents.

## Consequences
- More calls per multi-page document, bounded by ADR 0014 budgets.
- Line items spanning pages need a deterministic merge step in services (documented in Phase 3).
