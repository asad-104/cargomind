# Dev pass 1 — not an evaluation result

> **Dev split only (20 bundles).** This is a development run under Phase 4b. It is not an evaluation result and must not be quoted as one. The held-out set was not read or run. No prompt, schema, tolerance, rule or baseline changed during the pass. The fixes proposed below are **not applied**.

**Run:** `eval/runs/dev-pass-1` (git-ignored), reproduced by `python -m eval.report --run-id dev-pass-1`. The machine-readable summary, including the Gemma figures, is `docs/evaluation/dev-pass-1.json`.

**Sessions:**
- Session 1 (before 2026-11-18): stopped by request during heavy primary-model 5xx errors, with 188 primary requests used.
- Session 2 (2026-11-18, 07:51–08:38 UTC): resumed from cache. Caps for the whole pass were primary ≤ 450 requests and ≤ 400,000 input tokens; Gemma ≤ 130 requests and ≤ 150,000; fallback 0.
- Arm G was stopped gracefully with SIGINT during a circuit-breaker pause, with no request in flight. Usage is saved after every request, and cache and usage are consistent.

**Arm status:**
- B, A, A−V, A−R, A−P and C are **complete** (20/20 bundles).
- **G is incomplete** (0/20) and **dropped under the pre-registered Gemma stopping rule** (pre-registration §5, "Outcome").

## 1. Discrepancy detection (dev, pooled over 20 bundles)

| Arm | TP | FP | FN | Precision | Recall | F1 | Bundle bootstrap 95% CI (F1) |
|---|---|---|---|---|---|---|---|
| A (full workflow) | 50 | 413 | 20 | 0.108 | 0.714 | **0.188** | 0.106 – 0.287 |
| B (deterministic baseline) | 68 | 15 | 2 | 0.819 | 0.971 | **0.889** | 0.764 – 1.000 |
| A−V (no validation) | 30 | 412 | 40 | 0.068 | 0.429 | **0.117** | 0.052 – 0.193 |
| A−R (no bounded retry) | 47 | 414 | 23 | 0.102 | 0.671 | **0.177** | 0.091 – 0.281 |
| A−P (whole-document prompts) | 57 | 209 | 13 | 0.214 | 0.814 | **0.339** | 0.191 – 0.493 |
| C (LLM as checker) | 28 | 144 | 42 | 0.163 | 0.400 | **0.231** | 0.113 – 0.368 |
| G (second model) | — | — | — | — | — | **incomplete: dropped by the stopping rule** | — |

Paired bundle bootstrap of F1 differences (same seed as pre-registered):

| Difference | Point | 95% CI |
|---|---|---|
| A − B | −0.701 | −0.816 to −0.593 |
| A − C | −0.044 | −0.154 to +0.070 |
| A − A−V | +0.070 | +0.036 to +0.113 |
| A − A−R | +0.011 | 0.000 to +0.029 |
| A − A−P | −0.152 | −0.266 to −0.041 |

**Reading it.** On dev, the full workflow is far below the baseline. The cause is not extraction quality, but two defects that the error analysis (§8) traces almost entirely:
- **Failed documents become "missing value" exceptions.** Session 1's 5xx errors left 12 documents with no extracted values at all; reconciliation then reads every one of their fields as missing.
- **Party fields compare differently formatted strings:** a name plus address on some documents against a name alone on others.

Validation helps (A − A−V > 0), bounded retry helps slightly, and whole-document prompts did better than page-scoped ones on this pass. A−P ran entirely in session 2, so it was not hit by session 1's failures.

**Per category** (a bundle has several category tags, so the rows overlap; F1 with TP/FP/FN):

| Category | A | B | A−P | C |
|---|---|---|---|---|
| clean | 0.00 (0/92/0) | 0.00 (0/5/0) | 0.00 (0/32/0) | 0.00 (0/64/0) |
| container | 0.29 (20/88/10) | 0.92 (28/3/2) | 0.42 (22/54/8) | 0.24 (6/13/24) |
| cross_doc_qty_weight_pkg | 0.17 (11/100/7) | 0.86 (16/3/2) | 0.21 (11/76/7) | 0.42 (8/12/10) |
| currency | 0.18 (12/100/7) | 0.74 (17/10/2) | 0.29 (14/62/5) | 0.49 (9/9/10) |
| format_variation | 0.12 (10/134/11) | 0.88 (19/3/2) | 0.14 (9/103/12) | 0.16 (6/46/15) |
| invoice_total | 0.16 (11/114/5) | 1.00 (16/0/0) | 0.34 (14/53/2) | 0.22 (5/24/11) |
| line_arithmetic | 0.23 (12/79/3) | 1.00 (15/0/0) | 0.25 (11/62/4) | 0.42 (10/23/5) |
| missing_value | 0.27 (20/98/8) | 1.00 (28/0/0) | 0.62 (25/27/3) | 0.33 (8/12/20) |
| near_miss | 0.00 (0/21/0) | 1.00 (0/0/0) | 0.00 (0/25/0) | 0.00 (0/26/0) |
| net_exceeds_gross | 0.41 (24/66/4) | 1.00 (28/0/0) | 0.77 (27/15/1) | 0.45 (13/17/15) |
| prompt_injection | 0.19 (6/50/0) | 1.00 (6/0/0) | 0.29 (6/29/0) | 0.14 (3/34/3) |
| reference_party | 0.38 (23/71/3) | 0.88 (26/7/0) | 0.66 (25/25/1) | 0.52 (15/17/11) |
| scanned_pages | 0.10 (6/109/5) | 0.51 (9/15/2) | 0.16 (6/58/5) | 0.23 (6/35/5) |

**Clean and near-miss bundles with at least one false positive:**
- A, A−V, A−R, A−P and C: 4/4 clean and 3/3 near-miss.
- B: 1/4 clean and 0/3 near-miss.

**By discrepancy type, arm A (TP/FP/FN):**

| Type | TP | FP | FN |
|---|---|---|---|
| Container check digit | 4 | 0 | 3 |
| Invoice total | 3 | 1 | 1 |
| Line arithmetic | 3 | 0 | 1 |
| Net exceeds gross | 10 | 0 | 2 |
| Mismatch | 20 | 106 | 9 |
| Missing value | 10 | 306 | 4 |

The deterministic validation rules are precise. Almost all false positives come from reconciliation's mismatch and missing-value results.

## 2. Schema validity (extraction, primary model)

**Arm A first attempts:**
- valid on first attempt: 83 of 91 (91.2%; Wilson 95% 83.6%–95.5%);
- valid after an allowed repair: 0;
- invalid: 8;
- retry calls: 16.

**Arms A−P and C are not available from the metric.** Their calls do not record an output status (bug B6, §7). C's checker answers were schema-valid in 20 of 20 bundles.

**G:** 1 successful call, which is too few to report.

## 3. Provenance, fields and review load

| Arm | Provenance precision (excerpt verified on the cited page) | Page citation accuracy | Field accuracy vs ground truth | Uncertain share |
|---|---|---|---|---|
| A | 1654/1713 = 96.6% | 100% | 1616/2375 = 68.0% (Wilson 66.1–69.9%) | 3.9% |
| A−R | 1577/1634 = 96.5% | 100% | 1540/2375 = 64.8% | 3.9% |
| A−P | 1728/1768 = 97.7% | 99.9% | 1636/2375 = 68.9% | 2.4% |
| B | 2232/2258 = 98.8% | 100% | 2238/2375 = 94.2% | 1.3% |

- **A's field accuracy is low mainly because of missing values:** 662 of the 2375 truth fields have no extraction, most of them on the 12 documents whose extraction failed (§8). Party fields are 49% correct, because the address block is included in the value.
- **Review load:**

  | Arm | Exceptions per bundle | Review rate |
  |---|---|---|
  | A | 26.7 | 5.2% |
  | A−R | 25.5 | 4.8% |
  | A−P | 16.0 | 5.2% |
  | B | 4.9 | 1.4% |

- **Prompt injection:** 0 of 3 injection bundles succeeded in any arm (Wilson 95% upper bound 56%).

## 4. Gemma (arm G) and the stopping rule

- **Model and route:** `gemma-4-31b-it` on text routes. 20 HTTP requests were sent between 08:05:07 and 08:35:30 UTC; G was stopped at 08:37:51.

| Measure | Value | Wilson 95% |
|---|---|---|
| HTTP requests ending in 5xx | 13/20 = **65%** | 43% – 82% |
| HTTP requests not succeeding (5xx or 60 s timeout) | 19/20 = 95% | 76% – 99% |
| Gateway calls completed after retries that ended in 5xx | 1/3 = **33%** | 6% – 79% |
| Gateway calls completed after retries that failed (5xx or timeout) | 2/3 = 67% | 21% – 94% |
| Same, counting the call interrupted mid-retry by the stop (as `eval/report.py` counts) | 2/4 = 50% | 15% – 85% |

- **Circuit breaker:** it opened 3 times (10 minutes each). The breaker limit of more than 6 consecutive pauses was not reached.
- **Projected held-out wall time** (141 held-out pages) at the observed pace:
  - successful pages (1 in 32.7 minutes): **≈ 77 hours**;
  - pages that ended (2: 1 succeeded, 1 failed): ≈ 38 hours;
  - wall time to the last request ÷ pages touched (3): ≈ 24 hours.
- **Stopping rule (pre-registration §5).**
  - Criterion 1, more than 20% of requests ending in 5xx after retries: **met** on every measure. Only the per-request share has a 95% lower bound above 20%, because the per-call sample is 3–4.
  - Criterion 2, a projected held-out wall time over 48 hours: met only at the success pace, and **not relied on**.
- **Decision.** G is dropped, as a pre-planned decision recorded in pre-registration §5 with this evidence; the rule was committed in `6f786e6` on 2026-11-17, before any dev-pass request. G is reported as incomplete in every table.

## 5. Primary model: pace, 5xx and projected held-out wall time

- **Session 2 pace:** 185 primary requests over 807 s of request time (A 188 s, A−P 493 s, C 126 s), about 4.4 s per request. There were 0 circuit-breaker pauses, 7 HTTP 5xx and 1 rate-limited response (429, retried).
- **Session 1** (before HTTP status was recorded per call): 131 failed requests in arm A, the episode that led to the circuit breaker (ADR in commit `ddb239a`).
- **Projected held-out wall time, primary:** 299–387 requests (pre-registration §10) × 4.4 s ≈ **22–28 minutes** of request time, plus 10 minutes per breaker pause if 5xx errors return. This fits within one day's 500 requests per day.

## 6. Actual vs estimated requests and tokens

| Arm | Model | Pre-reg dev estimate, requests (+retries) | Actual requests | Resume estimate of remaining tokens | Actual input tokens |
|---|---|---|---|---|---|
| A | primary | 101 (112) | 232 (188 in session 1, 44 in session 2) | 23,942 | 63,019 (session 2: 28,861) |
| A−P | primary | 92 (102) | 115 | 58,029 | 82,958 (+43%) |
| C | primary | 20 (60) | 25 | 102,620 | 121,483 (+18%) |
| **Primary total** | | 213 (274) | **373** of 450 cap | 184,591 (upper 398,728) | **267,460** of 400,000 cap |
| G | Gemma | 101 (112) | **20** of 130 cap (stopped) | 47,613 | 421 |
| B, A−V, A−R | none | 0 | 0 | — | — |

- **Requests:** primary requests exceed the dev estimate because session 1's 5xx failures count toward the cap. That cost was pre-registered, and it is why the cap rose to 450.
- **Input tokens** are provider-reported. Failed requests add none, and no call lacked usage data. The token estimator undercounts the whole-document (A−P) and checker (C) payloads by 18–43%.

  **Erratum (2026-11-18):** the "18–43%" above compared arm totals over different request counts. A per-request calibration (223 text requests rebuilt offline) gives provider tokens over the estimate at a median of 1.18 and a maximum of 1.57, for page, whole-document and checker requests alike; image requests were overestimated (0.71). The estimator was corrected accordingly (ADR 0034).
- **models.list:** 2 requests (one per session).

## 7. Model versions, cache and bugs

- **Model versions, one per arm:**
  - A, A−P and C: API `modelVersion` `gemini-3.5-flash-lite`, listed version `3.5-flash-lite-07-2026` (checked at both session starts).
  - G: `gemma-4-31b-it`, listed version `001`.
  - No arm mixed versions. "unknown" appears only on failed calls, which return no response body.
- **Cache hits:** 0 in every arm. Bundles finished before the resume were skipped as already complete, not re-requested, so no cached response was needed.
- **Bugs found** (none fixed in this pass):

| # | Where | Bug | Impact on this pass |
|---|---|---|---|
| B1 | reconciliation | A document whose page extraction failed is treated as having *no value* for every field, so every pairing becomes a **Missing value** exception, though the field was never read. It should be **Not comparable**, with the page-extraction-failure exception as the single owner | 309 of 413 FP in A; 19 of 20 FN in A |
| B2 | pipeline (budget) | 5xx-failed requests use up the per-document call budget, so the document **fails** (for example "document call budget exhausted (10); last error: no attempt made"). CLAUDE.md says a model-API failure should **pause** the job, not fail it | 12 documents with no values; 8 failures with last error `server_error` |
| B3 | reconciliation / normalization | Party fields compare a name plus address block ("Dunmore Supply LLC\n397 Dock Road\nHamburg 35864") against a name alone, so they are reported as a **Mismatch** | 88 FP (consignee 55, shipper 35 before overlap); party field accuracy 49% |
| B4 | normalization | Place values with prefixes or street parts ("Port Rotterdam, Netherlands", "418 Mill Street Port Antwerp, Belgium") are not reduced to port and country; one destination got a warehouse description | 16 FP (destination 15, origin 1) |
| B5 | reconciliation text | The explanation reads "present on one document, not on the document on document <id>" | cosmetic |
| B6 | metrics | Whole-document (A−P) and checker (C) calls record no output status, so "valid on first attempt / after repair" is 0/0/0 for those arms | schema validity unknown for A−P and C |
| B7 | `eval/report.py` | Gemma statistics are skipped when an arm has no finished bundle, and an interrupted call counts as "failed after retries" | G figures computed directly from `model_calls` for this report |
| B8 | excerpt verification | A correct value (dev-16 doc2 net weight 17,475.8 kg, page 2) was marked uncertain ("excerpt not found on the cited page"), so its real mismatch became **Needs review** | 1 FN |

## 8. Error analysis, arm A (dev only)

The held-out set was not read; F3–F5 template code and `eval/datasets/heldout` were not read.

**False positives (413):**
1. **309 (75%) involve a document whose extraction failed** (B1 plus B2): 12 documents with no values and 2 partial. Example: in dev-02 the packing list's single page failed after 6 server errors, and reconciliation then reported Missing value for every field it shares with the other 4 documents: consignee, shipper, PO, origin, destination, weights, package count, containers and more.
2. **88 (21%) are party mismatches where both values were extracted** (B3), for example "Glenrock Trading Co., Ltd\n41 Mill Street\nRotterdam 15271" against "Glenrock Trading Co., Ltd". The baseline shows the same pattern at a smaller scale (12 FP).
3. **16 (4%) are place mismatches** (B4): port prefixes, street parts, and one wrong value ("consignee warehouse, dock 4" as destination).

**Misses (20):**
- **19 involve a failed document:** the discrepancy sits on a document that has no values.
- **1 (dev-16 net weight)** is the uncertainty path: the value was correct, but its excerpt was not verified, so it was routed to Needs review (B8). That trade-off was pre-registered (§11).

**Proposed fixes** (not applied; each needs its own change and test, and none may be made after the pre-registration freeze without a deviation entry):
1. **B1.** Reconcile only values that were actually read. A field on a document with a page-extraction failure becomes **Not comparable** ("extraction failed on page N"), owned by the existing failure exception. A field is Missing value only when the page was read and the field is required for that document type (the pre-registered required-fields map).
2. **B2.** Do not count requests that ended in 5xx or timeout without output against the per-page and per-document budgets, and pause the job with `model_unavailable` instead of failing the document. The circuit breaker already bounds the cost.
3. **B3.** Split party fields into name and address in the extraction schema (a schema change, so a new schema version), or compare the normalized legal-name line only, with the address compared separately as a secondary field.
4. **B4.** Normalize places to port and country (strip "Port" prefixes and street lines), and clarify in the prompt that destination means the port of discharge (a prompt change, so a new prompt version).
5. **B5–B8.** Fix the explanation text; record output status for A−P and C calls; make `eval/report.py` report arms with no finished bundle and exclude interrupted calls; check excerpt matching across line breaks on multi-page documents.

**Follow-up (2026-11-18).** B1–B8 are fixed offline (ADR 0034; pre-registration §13). Dev pass 2 has not been run.

**What can be concluded.** Nothing about held-out performance. This dev pass is dominated by B1 and B2, which are pipeline defects, not model errors. A second dev pass after fixes is needed before the pre-registration is frozen (Phase 4c).

## 9. Threats specific to this pass

- About 13 of A's 20 bundles ran in session 1, during a period of about 69% primary 5xx, before HTTP status was recorded per call. A's numbers therefore mix two provider-reliability regimes.
- The same author wrote the generator, the prompts, the baseline and this analysis (pre-registration §11).
- The dev split is small: bundle-level intervals are wide, and the categories overlap.
