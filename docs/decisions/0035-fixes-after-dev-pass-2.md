# ADR 0035 — Fixes after dev pass 2 (output limit, truncation, cache key, aggregate rules, attempts)

**Status:** Accepted (2026-11-18); Consequences (request timeout) superseded in part by ADR 0036 (2026-11-18)

**Supersedes in part:**
- **ADR 0026, §"Model outputs are cached locally, keyed by …":** the response-cache key also includes the generation settings;
- **ADR 0008, "Malformed output" item 2 (retry when invalid):** an answer cut off at the output-token limit is not retried with the same settings;
- **ADR 0010, "Missing inputs give `not_applicable`":** extended to rules that aggregate across pages when a page failed.

All other decisions in those ADRs stand.

## Context
Dev pass 2 (`docs/evaluation/dev-pass-2.md`; dev only, not an evaluation result) found two new pipeline defects and one recording gap. Under the pre-registered dev-iteration rule, these justify a dev pass 3 limited to them:
- **a1, output-token limit.** Every invalid answer in the pass was cut off at the 2,048-token limit, at about 2,032 output tokens and with finishReason `MAX_TOKENS`. That was 20 answers in A and 24 in A−P. At temperature 0, each retry repeated the same cut, so the page failed after its attempts. This caused all 6 misses in A and lost 8 documents in A−P.
- **a2, INV-TOT-001 on an incomplete invoice.** The rule compared the invoice total with the line items that were read, while a page of the invoice had failed. This gave 1 false positive. B1 (ADR 0034) had already fixed the same problem for cross-document checks.
- **B6 remainder.** The gateway stored the attempt number only for calls with a page. Whole-document (A−P) and checker (C) calls therefore had no attempt number, and their first-attempt metrics showed 0.

The fixes are general rules, and each has a test that failed before the fix. No prompt, schema, tolerance, rule threshold, baseline or ground truth changes.

## Decision
1. **a1, output limit 8,192.**
   - **Evaluation.** Every evaluation model request asks for at most 8,192 output tokens. This is pinned in code (`eval/arms.py`, `EVAL_MAX_OUTPUT_TOKENS`), not read from `.env`, so the frozen code fixes it.
   - **App.** The default `MODEL_MAX_OUTPUT_TOKENS` is now 8,192, and `.env.example` says the same. A local `.env` that sets the variable still overrides the app default.
   - **Classification** keeps its 256-token answer limit; its answer is one enum value.
2. **a1, truncated answers are never accepted and never retried with the same settings.**
   - **Detection.** A response with finishReason `MAX_TOKENS` (or `length` from the dormant Mistral adapter) is incomplete by definition.
   - **Never accepted.** This holds even if it parses or could be repaired, because closing truncated JSON would silently drop line items.
   - **Recording.** The model call is recorded with `output_status = invalid` and `error_code = output_truncated`, which is a failure reason of its own.
   - **Outcome.** The page fails at once, with an explanation that starts "output_truncated". The same applies to A−P (the document gets no values) and to C (the bundle is not schema-valid).
   - **Why no retry.** At temperature 0, a retry with the same settings repeats the cut and spends quota.
3. **a1, generation settings in the cache key.** The response-cache key adds temperature, maximum output tokens and the thinking setting of the model called. A response made with other settings is therefore never replayed.
   - **A−R lookup.** A−R reads A's first attempts through the same key, rather than by document, page and attempt.
   - **Dev pass 3** re-runs A, A−P and C in full, because their keys changed.
4. **a2, rules that aggregate across pages.**
   - **Rule.** A validation rule whose inputs come from every page of the document (`PAGE_AGGREGATE_RULES`; in v1 only `INV-TOT-001`) returns `not_applicable` with the reason "page N extraction failed" when a page of the document failed.
   - **Ownership.** The page-extraction-failure exception owns the gap, and the rule raises no exception. This is the same principle as B1.
   - **Unchanged rules.** INV-LINE-001, DOC-WGT-001 and CNTR-FMT-001 read only values that were extracted, and are unchanged.
   - **Version.** Validation rules become `val-rules-v2`.
5. **B6 remainder.**
   - **Recording.** The gateway records the attempt number on every model call, including whole-document and checker calls.
   - **Metrics.** First-attempt metrics for A−P and C now come from the database. They no longer need to be recovered from the cache.
   - **New counts.** The metrics add `invalid_truncated` (first attempts cut off at the limit) and `truncated_calls`.

## Consequences
- **Larger answers.** Answers that used to be cut off can now complete. A complete answer at about 2,000–8,000 output tokens takes longer. The 60-second request timeout is unchanged. A timeout pauses the job (B2) and is not a failed attempt.
- **Budget.** The monthly-budget reservation per request rises by the larger output limit. Input-token caps and TPM reservations are unchanged.
- **Cache.** Cached outputs from dev passes 1 and 2 are not reused by any key-based lookup.
- **Versions.** Prompt, schema, reconciliation and pipeline versions are unchanged (`p4b:extract-v2:schema-v2`). Validation rules become `val-rules-v2`.
