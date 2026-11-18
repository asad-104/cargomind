# Dev pass 2 — not an evaluation result

> **Dev split only (20 bundles).** This is a development run under Phase 4b, after the dev pass 1 fixes (ADR 0034; pre-registration §13). It is not an evaluation result. The held-out set was not read or run. No prompt, schema, tolerance, rule, baseline or ground truth changed during the pass. The defects found below are **not fixed**.

**Run:** `eval/runs/dev-pass-2` (git-ignored). The summary is `docs/evaluation/dev-pass-2.json` (built with `python -m eval.report --run-id dev-pass-2`, plus the offline figures noted below).

| Item | Value |
|---|---|
| Date | 2026-11-18, 11:23–11:49 UTC, one session |
| Versions | pipeline `p4b:extract-v2:schema-v2`; prompts `extract-v2`, `extract-image-v2`, `extract-whole-v2`, `extract-whole-image-v2`, `checker-v2`; baseline `baseline-v2`; ground truth truth-v2 (manifest `ad7db9d0…`) |
| Caps for the whole pass | primary ≤ 320 requests and ≤ 500,000 input tokens; Gemma 0; fallback 0 |
| Estimate printed before the run | primary 213 requests (upper 274) and 386,906 input tokens (upper 763,897): within the caps. Gemma 0 |
| Runner change before the pass (commit `c9795a7`) | the cap check counts only the selected arms (the dropped arm G no longer counts against the Gemma cap of 0), and daily-quota and rate-limit pauses are waited out until their resume time |
| Arms complete (20/20) | B (offline), A, A−V and A−R (from A's cache), A−P, C |
| Arm G | **not run: dropped** under the pre-registered stopping rule (dev pass 1) |
| Usage | 269 primary requests (cap 320) and 301,864 input tokens (cap 500,000), plus 1 models.list. Gemma 0 |
| Provider errors | 24 HTTP 5xx and 2 rate-limited responses (429), all recovered by the gateway's retries |
| Pauses | none: 0 circuit-breaker pauses, 0 quota pauses |

## 1. Discrepancy detection (dev, pooled, truth-v2)

| Arm | TP | FP | FN | Precision | Recall | F1 | Bundle bootstrap 95% CI |
|---|---|---|---|---|---|---|---|
| A (full workflow) | 57 | 13 | 6 | 0.814 | 0.905 | **0.857** | 0.725 – 0.946 |
| B (deterministic baseline) | 63 | 15 | 0 | 0.808 | 1.000 | **0.894** | 0.773 – 1.000 |
| A−V (no validation) | 34 | 12 | 29 | 0.739 | 0.540 | **0.624** | 0.463 – 0.743 |
| A−R (no bounded retry) | 57 | 34 | 6 | 0.626 | 0.905 | **0.740** | 0.538 – 0.898 |
| A−P (whole-document prompts) | 54 | 28 | 9 | 0.659 | 0.857 | **0.745** | 0.525 – 0.906 |
| C (LLM as checker) | 35 | 45 | 28 | 0.438 | 0.556 | **0.490** | 0.241 – 0.694 |
| G (second model) | — | — | — | — | — | **not run: dropped by the stopping rule** | — |

Paired bundle bootstrap of the F1 differences:

| Difference | Point | 95% CI |
|---|---|---|
| A − B | −0.036 | −0.156 to +0.077 |
| A − C | +0.368 | +0.171 to +0.574 |
| A − A−V | +0.233 | +0.133 to +0.361 |
| A − A−R | +0.117 | 0.000 to +0.254 |
| A − A−P | +0.112 | 0.000 to +0.237 |

**Clean and near-miss bundles with at least one false positive:**

| Arm | Clean | Near-miss |
|---|---|---|
| A | 2 of 4 | 0 of 3 |
| B | 1 of 4 | 0 of 3 |
| A−R | 3 of 4 | 0 of 3 |
| A−V and A−P | 2 of 4 | 0 of 3 |
| C | 2 of 4 | 3 of 3 |

**Reading it.**
- On dev, A no longer collapses. It is close to B, with a difference interval that spans 0. This says nothing about held-out performance.
- Validation (A − A−V), bounded retry (A − A−R) and page-scoped prompts (A − A−P) all help on dev.
- The LLM-as-checker arm C is far below A.

## 2. Dev pass 1 vs dev pass 2 (like-for-like: dev pass 1 re-scored on truth-v2)

| Arm | Dev pass 1 TP/FP/FN | Dev pass 1 F1 (95% CI) | Dev pass 2 TP/FP/FN | Dev pass 2 F1 (95% CI) | Pass 2 − pass 1 (paired 95% CI) |
|---|---|---|---|---|---|
| B | 61/22/2 | 0.836 (0.706–0.954) | 63/15/0 | 0.894 (0.773–1.000) | +0.058 (0.000 to +0.130) |
| A | 44/419/19 | 0.167 (0.093–0.263) | 57/13/6 | 0.857 (0.725–0.946) | +0.690 (+0.574 to +0.787) |
| A−V | 24/418/39 | 0.095 (0.038–0.164) | 34/12/29 | 0.624 (0.463–0.743) | +0.529 (+0.409 to +0.625) |
| A−R | 41/420/22 | 0.156 (0.078–0.256) | 57/34/6 | 0.740 (0.538–0.898) | +0.584 (+0.406 to +0.743) |
| A−P | 50/216/13 | 0.304 (0.168–0.445) | 54/28/9 | 0.745 (0.525–0.906) | +0.441 (+0.340 to +0.536) |
| C | 28/144/35 | 0.238 (0.116–0.386) | 35/45/28 | 0.490 (0.241–0.694) | +0.251 (+0.039 to +0.449) |
| G | 0 of 20 bundles (stopped) | — | not run (dropped) | — | — |

**Caveats on the comparison:**
- The model, prompts, schema, pipeline and baseline all changed between the passes.
- Dev pass 1's arm A also ran partly during a heavy-5xx period.
- These are dev-only comparisons of pipeline versions, not results.

## 3. Schema validity, provenance, fields and review load

**Schema validity:**

| Arm | First attempts | Notes |
|---|---|---|
| A | 93 of 101 valid (92.1%; Wilson 95% 85.1%–95.9%); 0 valid after repair; 8 invalid | 17 retry calls |
| A−P | 84 of 92 valid; 8 invalid, and those 8 documents were invalid on all 3 attempts | recomputed offline from the response cache (see T1 below) |
| C | 20 of 20 valid on the first attempt | |

**Every invalid answer was cut off at the output-token limit:** `finish_reason` `MAX_TOKENS` at 2,031–2,034 output tokens, against `MODEL_MAX_OUTPUT_TOKENS` = 2,048. That is 20 answers in A and 24 in A−P. Valid answers used at most 1,988 tokens (A) and 1,857 (A−P). See §6 (a1).

**Provenance, fields and review load:**

| Arm | Provenance precision | Page citation | Field accuracy | Party names | Places | Uncertain share | Exceptions per bundle | Review rate |
|---|---|---|---|---|---|---|---|---|
| A | 2116/2175 = 97.3% | 100% | 1963/2375 = 82.7% (Wilson 81.1–84.1%) | 95.2% (dev pass 1: 49%) | 91.7% | 3.1% | 5.4 (dev pass 1: 26.7) | 3.1% |
| A−R | 97.2% | 100% | 79.0% | 92.9% | 89.0% | 3.2% | 6.1 | 3.2% |
| A−P | 97.5% | 100% | 70.8% | 90.5% | 89.0% | 2.6% | 5.1 | 2.0% |
| B | 97.7% | 100% | 94.2% | 98.2% | 100% | 2.4% | 4.6 | 1.2% |

**Prompt injection:** 0 of 3 injection bundles succeeded in A, B, A−R or A−P.

## 4. Requests, tokens, versions, cache, pace

| Arm | Estimated requests (upper) | Actual requests | Estimated input tokens (conservative) | Actual input tokens |
|---|---|---|---|---|
| A | 101 (112) | 126 | 105,650 | 84,164 |
| A−P | 92 (102) | 121 | 104,176 | 94,012 |
| C | 20 (60) | 22 | 177,080 | 123,688 |
| **Primary** | **213 (274)** | **269** | **386,906** | **301,864** |
| B, A−V, A−R | 0 | 0 | — | — |

- **A and A−P exceeded their upper request estimates.** The output-limit truncation (a1) made every attempt on a long page or document fail and retry. A also had 10 HTTP 503 retries.
- **Tokens stayed under the conservative estimate:** 0.78 × the estimate overall. No request was underestimated beyond the cap.
- **Model version:** one per arm. A, A−P and C report API `modelVersion` `gemini-3.5-flash-lite`, with listed version `3.5-flash-lite-07-2026` checked at the start; "unknown" appears only on failed calls.
- **Cache:** 0 cache hits. New prompt and schema versions mean new cache keys.
- **Pace:** 269 requests over 1,503 s of request time, about 5.6 s per request, with 0 breaker pauses.
- **Projected held-out wall time:** 299–387 primary requests (pre-registration §10) gives **about 28–36 minutes** without pauses, within one day's 500 requests per day.
- **Arm G:** not run.

## 5. Are B1–B8 fixed? (checked against the data)

| Fix | Evidence in dev pass 2 | Verdict |
|---|---|---|
| B1 (failed pages, required-only Missing value) | A recorded 47 Not comparable results "extraction failed on page N", none of them predictions. 0 Missing value predictions involve a failed page, and **0 Missing value false positives** (dev pass 1: 306). The 7 Missing value results all match truth-v2 | **Confirmed** |
| B2 (5xx/timeouts pause, never fail) | 24 HTTP 5xx across arms; in A, 10 × 503 and 1 × 429, all recovered. **0 page failures with a server error** (dev pass 1: 8). All 92 A jobs succeeded | **Confirmed.** No breaker pause happened, so the pause path ran in tests only |
| B3 (party name only) | **0 party-mismatch false positives** in A (dev pass 1: 88). Party-name accuracy 95.2% (was 49%) | **Confirmed** |
| B4 (places as port and country) | "Port X, Country" against "X, Country" now matches (for example dev-06). But 12 new destination false positives come from the model returning an incomplete or wrong value; see §6 (b1, b2) | **Normalization confirmed**; the remaining place false positives are not normalization failures |
| B5 (explanation text) | Missing value rows read "… is on document X but not on document Y, where it is required" | **Confirmed** |
| B6 (output status for A−P and C) | `output_status` is recorded on every A−P and C answer (A−P: 84 valid, 24 invalid; C: 20 valid). But these calls are stored **without an attempt number**, so the report's first-attempt metric still shows 0/0/0 | **Partly fixed**: new defect T1 |
| B7 (report completeness) | No arm was stopped or interrupted in this pass, so the data cannot show it. Covered by tests | **Not exercised** |
| B8 (digit–unit spacing) | 8 extracted fields in A matched as `normalized_spacing` and are verified instead of uncertain | **Confirmed** |
| Estimator | Actual input tokens were 0.78 × the conservative estimate, never above it | **Confirmed** |

## 6. Error analysis, arm A (dev only; held-out not read)

Every false positive and miss was traced to its reconciliation row, extracted values, excerpts and page failures. Classification: (a) new pipeline defect, (b) model extraction error, (c) expected trade-off.

**A's 13 false positives:**

| Bundle | Key | Cause | Class |
|---|---|---|---|
| dev-16 | invoice_total (doc4) | Page 1 of the invoice failed (output truncated, a1), so its line items are missing. INV-TOT-001 still ran, comparing page 2's invoice total with an incomplete line sum. **Within-document validation does not account for failed pages** (B1 fixed this for reconciliation only) | **(a2)** |
| dev-08 | destination × 4 (doc6 against each other document) | The delivery instruction prints "Port Antwerp, Belgium"; the model returned the value "Port Antwerp" (country dropped). Its excerpt holds the full text | (b1) |
| dev-18 | destination × 3 (doc1) | Printed "410 Industrial Park Ave Port Hamburg, Germany"; the value returned was "Port Hamburg" | (b1) |
| dev-19 | destination × 2 (doc2) | Printed "Port Valencia, Spain"; the value returned was "Port Valencia" | (b1) |
| dev-14 | destination × 3 (doc4) | The model took "Hamburg 51584" (an address line) as the destination; the truth is "Chennai, India". The same error occurred in dev pass 1 | (b2) |

- **b1 is associated with prompt v2.** Under extract-v1 (dev pass 1) the same three documents returned the full printed text ("418 Mill Street Port Antwerp, Belgium", and so on). Under extract-v2, which says "destination is the port of discharge, each as printed", the model returned only the port.
- **It is still a model extraction error.** The value is not "exactly as printed", as both prompt versions require, and the normalization works as specified.
- **10 of the other 14 delivery instructions came back complete** ("Rotterdam, Netherlands", and so on).

**A's 6 misses:**

| Bundle | Key | Cause | Class |
|---|---|---|---|
| dev-01 | line_arithmetic (doc3) | The wrong line is on a page whose output was truncated on all 3 attempts | **(a1)**, then (c) |
| dev-01 | mismatch total_quantity (doc2, doc3) | The invoice's page with the total failed (truncated), so the result is Not comparable | **(a1)**, then (c) |
| dev-15 | line_arithmetic (doc2) | The wrong line is on the truncated page 1 | **(a1)**, then (c) |
| dev-16 | container_check_digit (doc2) | The containers are on a truncated page | **(a1)**, then (c) |
| dev-16 | container_check_digit (doc4) | The containers are on a truncated page | **(a1)**, then (c) |
| dev-16 | mismatch currency (doc1, doc4) | The invoice's page 1 failed (truncated), so the result is Not comparable | **(a1)**, then (c) |

- **The mechanism is the intended B1 trade-off (c):** a failed page gives Not comparable, never a guessed value.
- **The root cause is a pipeline defect (a1):** six pages in A failed only because the answer was cut off at the output limit.

**New pipeline defects (a):**
1. **a1, output-token limit too small.**
   - **Evidence:** every invalid answer in the pass (A 20, A−P 24) has `finish_reason` `MAX_TOKENS` at about 2,032 tokens, against a 2,048 limit.
   - **Why retries don't help:** at temperature 0 the retry repeats the same truncation, so the attempt budget is spent for nothing and the page fails. Pages with many line items, or with schema-v2's split party fields, exceed the limit.
   - **Impact:** all 6 of A's misses, 1 false positive (via a2), 6 failed pages in A, and 8 documents lost entirely in A−P. Dev pass 1 had the same signature (6 page failures with "invalid JSON"), but its cause was not identified then.
   - **Proposed fix (not applied):** raise the output limit within the free tier, and treat a `MAX_TOKENS` finish as non-retryable at the same limit. Any change goes through the pre-registration change log.
2. **a2, within-document validation ignores failed pages.**
   - **Problem:** INV-TOT-001 compares the invoice total with the sum of line totals even when a page of the invoice failed.
   - **Impact:** 1 false positive.
   - **Proposed fix (not applied):** rules that need data from the whole document (INV-TOT-001) return Not applicable when any page of the document failed, mirroring B1.

**Evaluation-tooling defect (no effect on predictions):**
- **T1:** the gateway stores `attempt` only on page-scoped calls (`attempt=ctx.attempt if ctx.page is not None`). Whole-document (A−P) and checker (C) calls lose it, so `eval/metrics.py`'s first-attempt validity shows 0/0/0 for those arms. The per-attempt figures above were recomputed offline from the response cache.
- **Proposed fix (not applied):** record the attempt on every call.

**Model extraction errors (b):**
- **b1:** 3 delivery-instruction destinations returned without the country (9 false positives), associated with the wording of prompt v2.
- **b2:** 1 destination taken from an address line (3 false positives).

**Expected trade-offs (c):** the Not comparable results on failed pages (B1) that produced the 6 misses. Their root cause is a1.

## 7. The dev-iteration rule

The pre-registered rule (§13): "Dev pass 3 runs only if dev pass 2 reveals new pipeline defects; it is never run to improve arm A's score. If A does not beat B after dev pass 2, that is reported as the pre-registered outcome."

- **(a) items exist: a1 (output-token truncation) and a2 (validation on documents with a failed page).** Both are new pipeline defects found in this pass. They cause 7 of A's 19 errors and 8 lost documents in A−P. **By the rule, they justify a dev pass 3**, limited to fixing a1 and a2 (and the tooling defect T1).
- **The (b) items (b1, b2; 12 false positives) do not justify a dev pass 3**, and neither do the (c) items.
  - **b1 is a candidate prompt change, and it is not proposed under this rule.** It appeared with the v2 wording, so a prompt change could plausibly remove it. But a prompt change made to remove those false positives would be a change to improve A's score, which the rule forbids. It is reported, not proposed.
- **A does not beat B on this dev pass** (A − B = −0.036, CI −0.156 to +0.077). This is a dev observation, not the pre-registered held-out outcome. The rule's "if A does not beat B after dev pass 2" clause is reported here as observed.
- Whether to run dev pass 3 is your decision. Nothing was started.

## 8. Threats specific to this pass

- The dev split is small (20 bundles), and the categories overlap. The intervals are wide.
- The same author wrote the generator, prompts, baseline and this analysis (pre-registration §11).
- The v2 prompt and schema were written after looking at dev pass 1 errors on the same dev bundles, so dev results flatter the pipeline relative to held-out.
