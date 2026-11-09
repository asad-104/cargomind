# ADR 0024 — ModelCall entity as the single source of usage

**Status:** Accepted

## Context
Several features need model usage numbers: `GET /usage` with its in-app token counter (AC-60), the monthly budget check (ADR 0006), per-document cost and latency metrics, and the evaluation's calls, tokens and latency figures. These numbers must not be estimated, duplicated across tables, or stored next to document content (hard rules 1 and 2).

## Decision
- One table, `model_calls`, with one row per model request, successful or not:

  | Column | Notes |
  |---|---|
  | `id` | primary key |
  | `job_id` | ProcessingJob, nullable (e.g. evaluation runs outside a job) |
  | `document_id` | nullable |
  | `page` | nullable (null for document-level calls) |
  | `provider`, `model`, `model_version`, `prompt_version` | as configured / templated |
  | `input_tokens`, `output_tokens` | **as reported by the provider**; null if not reported, never estimated |
  | `latency_ms` | measured wall time of the request |
  | `status` | succeeded, failed, rate_limited, timeout |
  | `error_code` | short code, no message bodies from the provider |
  | `created_at` | UTC timestamp |

- **No prompt text, no response text, no document content and no headers** are stored in this table.
- `GET /usage`, the budget check and per-document metrics are computed only by querying this table. With no rows, they return the zeros produced by the query.
- `job_id` and `document_id` use non-cascading references (`ON DELETE SET NULL`), so monthly usage stays correct after a shipment is deleted.

## Alternatives considered
- **Token counts on ExtractedField:** duplicates data, and loses failed calls.
- **Provider dashboard only:** not available offline or in the app, and not per document.
- **Storing prompts and responses for debugging:** risks content leakage. The evaluation cache (ADR 0021) is a separate, gitignored, local store keyed by hashes.

## Consequences
- Usage is auditable and reproducible from one table.
- Calls with missing provider usage show as "unknown", not zero, in usage totals (they are counted separately).
- Phase 2 creates the table and `/usage` on top of it; rows appear only once the adapter exists (Phase 3).
