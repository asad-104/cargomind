# Dev pass 3 — not an evaluation result

> **Dev split only (20 bundles).** This is a development run under Phase 4b, after the dev pass 2 fixes (ADR 0035, ADR 0036; pre-registration §14). It is not an evaluation result. The held-out set was not read or run. No prompt, schema, tolerance, rule, baseline or ground truth changed during or after the pass.

**Run:** `eval/runs/dev-pass-3` (git-ignored). The summary is `docs/evaluation/dev-pass-3.json`. It was built with `python -m eval.report --run-id dev-pass-3`, plus a `pass2_vs_pass3` section: the paired bundle bootstrap of each arm's pass 3 − pass 2 F1, using the same seed and 10,000 resamples as §9.

| Item | Value |
|---|---|
| Date | 2026-11-19, 08:43–09:01 UTC, one session |
| Versions | pipeline `p4b:extract-v2:schema-v2`; validation `val-rules-v2`; prompts `extract-v2`, `extract-image-v2`, `extract-whole-v2`, `extract-whole-image-v2`, `checker-v2`; baseline `baseline-v2`; ground truth truth-v2 (manifest `ad7db9d0…`) |
| Generation | temperature 0; max output tokens 8,192; thinking MINIMAL; request timeout 120 s (all part of the cache key or pinned for evaluation; §14) |
| Caps for the whole pass | primary ≤ 320 requests and ≤ 500,000 input tokens; Gemma 0; fallback 0 |
| Estimate printed before the run | primary 213 requests (upper 274) and 386,906 input tokens (upper 763,897). The expected figures were within the caps; the upper token figure was above them, so the hard cap would have stopped the run if reached |
| Tooling change before the pass (commit `ef8b278`) | bundle listing skips hidden entries (§14); no effect on results |
| Arms complete (20/20) | B (offline), A, A−V and A−R (from A's results and cache), A−P, C |
| Arm G | **not run: dropped** under the pre-registered stopping rule (dev pass 1) |
| Usage | **214 primary requests (cap 320) and 282,639 input tokens (cap 500,000)**, plus 1 models.list. Gemma 0 |
| Provider errors | 1 HTTP 503, recovered by the gateway's retry. 0 rate-limited responses |
| Pauses | none: 0 circuit-breaker pauses, 0 quota pauses |

## 1. Discrepancy detection (dev, pooled, truth-v2)

| Arm | TP | FP | FN | Precision | Recall | F1 | Bundle bootstrap 95% CI |
|---|---|---|---|---|---|---|---|
| A (full workflow) | 60 | 10 | 3 | 0.857 | 0.952 | **0.902** | 0.795 – 0.975 |
| B (deterministic baseline) | 63 | 15 | 0 | 0.808 | 1.000 | **0.894** | 0.773 – 1.000 |
| A−V (no validation) | 33 | 10 | 30 | 0.767 | 0.524 | **0.623** | 0.444 – 0.756 |
| A−R (no bounded retry) | 60 | 10 | 3 | 0.857 | 0.952 | **0.902** | 0.795 – 0.975 |
| A−P (whole-document prompts) | 61 | 9 | 2 | 0.871 | 0.968 | **0.917** | 0.826 – 0.984 |
| C (LLM as checker) | 34 | 61 | 29 | 0.358 | 0.540 | **0.430** | 0.256 – 0.614 |
| G (second model) | — | — | — | — | — | **not run: dropped by the stopping rule** | — |

Paired bundle bootstrap of the F1 differences:

| Difference | Point | 95% CI |
|---|---|---|
| A − B | +0.009 | −0.094 to +0.114 |
| A − C | +0.472 | +0.293 to +0.648 |
| A − A−V | +0.280 | +0.174 to +0.421 |
| A − A−R | 0.000 | 0.000 to 0.000 |
| A − A−P | −0.015 | −0.082 to +0.033 |

**Clean and near-miss bundles with at least one false positive:**

| Arm | Clean | Near-miss |
|---|---|---|
| A, A−V, A−R | 2 of 4 (7 FP) | 0 of 3 |
| B | 1 of 4 (5 FP) | 0 of 3 |
| A−P | 1 of 4 (4 FP) | 0 of 3 |
| C | 3 of 4 (16 FP) | 2 of 3 (4 FP) |

**Reading it.**
- **A vs B.** On dev, A and B are level: the difference is +0.009, with an interval from −0.094 to +0.114 that spans 0. This says nothing about held-out performance.
- **Validation** helps clearly (A − A−V).
- **Bounded retry has no effect in this pass.** A−R equals A exactly because every first attempt in A was schema-valid (§3), so no retry ever ran. In dev pass 2, almost all the retry benefit came from truncated answers, which a1 has since removed.
- **Whole-document prompts (A−P)** are level with A on dev now. In dev pass 2 they were far below A, but that gap came from the truncation (a1).
- **The LLM-as-checker arm C** is far below A. Most of its false positives are spurious Missing value claims: 45 FP of 61.

## 2. Dev pass 2 vs dev pass 3 (same truth-v2, same 20 bundles)

| Arm | Pass 2 TP/FP/FN | Pass 2 F1 (95% CI) | Pass 3 TP/FP/FN | Pass 3 F1 (95% CI) | Pass 3 − pass 2 (paired 95% CI) |
|---|---|---|---|---|---|
| B | 63/15/0 | 0.894 (0.773–1.000) | 63/15/0 | 0.894 (0.773–1.000) | 0.000 (0.000 to 0.000) |
| A | 57/13/6 | 0.857 (0.725–0.946) | 60/10/3 | 0.902 (0.795–0.975) | +0.045 (+0.008 to +0.103) |
| A−V | 34/12/29 | 0.624 (0.463–0.743) | 33/10/30 | 0.623 (0.444–0.756) | −0.001 (−0.041 to +0.036) |
| A−R | 57/34/6 | 0.740 (0.538–0.898) | 60/10/3 | 0.902 (0.795–0.975) | +0.162 (+0.029 to +0.324) |
| A−P | 54/28/9 | 0.745 (0.525–0.906) | 61/9/2 | 0.917 (0.826–0.984) | +0.172 (+0.028 to +0.369) |
| C | 35/45/28 | 0.490 (0.241–0.694) | 34/61/29 | 0.430 (0.256–0.614) | −0.059 (−0.219 to +0.128) |
| G | not run (dropped) | — | not run (dropped) | — | — |

**What changed in A, bundle by bundle:**
- **dev-01, dev-15:** one new TP each (line arithmetic). The wrong line sits on a page that was truncated in pass 2 and is read in pass 3 (a1).
- **dev-16:** the invoice_total FP is gone, and three new TPs appear: two container check digits and the currency mismatch. Those pages were truncated in pass 2 (a1, a2). Two net_weight TPs were lost; see b3 in §6.
- **dev-19:** two destination FPs are gone, but not because b1 was fixed. This time the model returned no destination at all for the delivery instruction (doc2; `null_reason` "not_on_page"), although it prints "Port Valencia, Spain". Nothing was compared, so there was no FP. That is still a model error (a missed value), with no detection effect here. b1 still appears on dev-08 and dev-18.

**Caveats on the comparison:**
- Generation settings changed between the passes (maximum output tokens and the timeout; §14), and so did validation (a2).
- Prompts, schemas, normalization, the baseline and ground truth did not change; B is identical, as expected.
- These are dev-only comparisons of pipeline versions, not results.

## 3. Schema validity, provenance, fields and review load

| Arm | First attempts | Truncated (`MAX_TOKENS`) | Retry calls | Largest output (tokens, limit 8,192) |
|---|---|---|---|---|
| A | 101 of 101 valid (Wilson 95% 96.3%–100%); 0 after repair | 0 | 0 | 5,697 |
| A−P | 92 of 92 valid; 0 after repair | 0 | 0 | 7,135 |
| C | 20 of 20 valid | 0 | 0 | 1,652 |

- These first-attempt figures come from the database for every arm. In dev pass 2 they were recovered from the cache (fix B6 / T1).
- A made 102 requests. One of them was an HTTP 503, retried by the gateway; it is not a schema retry.

**Provenance, fields and review load:**

| Arm | Provenance precision | Page citation | Field accuracy | Party names | Places | Quantities | Uncertain share | Exceptions per bundle | Review rate |
|---|---|---|---|---|---|---|---|---|---|
| A | 2469/2549 = 96.9% | 100% | 2308/2375 = 97.2% (Wilson 96.4–97.8%; pass 2 82.7%) | 100% | 97.2% | 84.2% | 3.3% | 5.7 (pass 2 5.4) | 4.2% |
| A−R | same as A | | | | | | | | |
| A−P | 97.0% | 99.9% | 97.6% | 100% | 97.9% | 89.7% | 3.2% | 4.7 | 2.3% |
| B | 97.7% | 100% | 94.2% | 98.2% | 100% | 92.9% | 2.4% | 4.55 | 1.2% |

- **Quantities.** 57 of A's 58 quantity misses are line-item quantities returned without their printed unit, for example "1,189" where "1,189 PCS" is printed. They are counted as wrong by the field-accuracy metric. This is a model formatting error (b), and it caused no detection error: reconciliation compares document totals.

**Prompt injection:** 0 of 3 injection bundles succeeded in A, B, A−R or A−P.

## 4. Requests, tokens, versions, cache, pace

| Arm | Estimated requests (upper) | Actual requests | Estimated input tokens (conservative) | Actual input tokens |
|---|---|---|---|---|
| A | 101 (112) | 102 | 105,650 | 71,044 |
| A−P | 92 (102) | 92 | 104,176 | 69,906 |
| C | 20 (60) | 20 | 177,080 | 141,689 |
| **Primary** | **213 (274)** | **214** | **386,906** | **282,639** |
| B, A−V, A−R | 0 | 0 | — | — |

- **Requests matched the estimate:** 214 against 213. The only extra request was the 503 retry.
- **Tokens:** 0.73 × the conservative estimate.
- **Model version:** one per arm. API `modelVersion` was `gemini-3.5-flash-lite`, with listed version `3.5-flash-lite-07-2026` checked at the start. "unknown" appears only on the failed 503 call.
- **Cache:** 0 hits. The cache key changed (§14), so A, A−P and C were re-run in full, as planned.
- **Pace:** about 18 minutes for the whole pass, with 0 pauses. The held-out projection in §10 (about 28–36 minutes, within one day's quota) still holds.

## 5. Are the dev pass 2 fixes confirmed? (checked against the data)

| Fix | Evidence in dev pass 3 | Verdict |
|---|---|---|
| a1 (output limit 8,192; `MAX_TOKENS` never accepted or retried) | **0 truncated answers** in any arm (pass 2: 20 in A, 24 in A−P). Largest outputs: 5,697 tokens (A) and 7,135 (A−P). 0 failed pages; all 92 A jobs succeeded | **Confirmed.** The truncation path itself was not exercised, so it is covered by tests only |
| a1 (cache key) | 0 cache hits; every A, A−P and C answer is new | **Confirmed** |
| a2 (aggregate rules on failed pages) | No page failed in this pass, so no rule needed to return Not applicable. The dev-16 invoice_total FP is gone, because its page is now read | **Not exercised.** Covered by tests (`test_devpass2_fixes.py`) |
| B6 remainder (attempt on every call) | First-attempt validity recorded for A−P (92/92) and C (20/20) | **Confirmed** |
| Ablation consistency (ADR 0036) | No unusable page in this pass | **Not exercised.** Covered by tests |
| Request timeout 120 s | 0 timeouts; p95 latency 8.1 s (A), 6.6 s (A−P) | **Confirmed** (no timeout occurred) |
| Hidden-file listing | 20 dev bundles listed | **Confirmed** |

## 6. Error analysis, arm A (dev only; held-out not read)

Every false positive and miss was traced to its reconciliation row, extracted values, excerpts and page text. They are classified as:
- (a) a new pipeline defect
- (b) a model extraction error
- (c) an expected trade-off

**A's 10 false positives** (all destination mismatches, all seen in dev pass 2):

| Bundle | Keys | Cause | Class |
|---|---|---|---|
| dev-08 (clean) | destination × 4 (doc6 against each other document) | The delivery instruction prints "Port Antwerp, Belgium"; the returned value was "Port Antwerp" | (b1) |
| dev-18 (clean) | destination × 3 (doc1) | Printed "… Port Hamburg, Germany"; the returned value was "Port Hamburg" | (b1) |
| dev-14 | destination × 3 (doc4) | An address line was taken as the destination, as in dev passes 1 and 2 | (b2) |

**A's 3 misses (new in this pass):**

| Bundle | Key | Cause | Class |
|---|---|---|---|
| dev-01 | mismatch total_quantity (doc2, doc3) | The packing list (doc2) prints "Total Qty 16,752" only on page 3. On page 1, which has no total, the model returned total_quantity "4,958", a figure printed nowhere on that page. The excerpt was not found, so the value is `uncertain`. Reconciliation saw two conflicting values in one document and returned **Needs review** ("conflicting values across pages"), not Mismatch | **(b3)**, then (c) |
| dev-16 | mismatch net_weight (doc2, doc3) and (doc2, doc4) | Same pattern. Page 2 prints "Net Wt 17,475.8 kg"; on page 1 the model returned "14,354.3 kg" with no excerpt (`uncertain`). Both comparisons are Needs review | **(b3)**, then (c) |

- **Why b3 is new.** In dev pass 2 these pages failed (truncated, a1), so the only total came from the last page. Once the pages are read (a1), the model sometimes reports a document total on a page that doesn't print one. A has 15 "conflicting values across pages" results in this pass, against 0 in pass 2.
- **The pipeline behaved as specified.**
  - The unprinted value was marked uncertain, because its excerpt was not found.
  - Reconciliation refused to pick one of two conflicting values (CLAUDE.md: "never silently pick one of two conflicting values"). It routed the pair to a human instead.
  - The cost is a missed detection, not a wrong one.
- **A−P shares the destination errors.** It has the same b1 and b2 FPs on dev-08 and dev-14, plus two b1 FPs on dev-19, where A returned no destination.
- **A−P's two dev-16 misses have a different cause.** Its whole-document answer returned the correct net weight, "17,475.8 kg", but cited page 1, while the value is printed on page 2. The excerpt was not found on the cited page, so the value is uncertain, and reconciliation returned Needs review. That is a model page-citation error (b4), again handled as specified (c).

**New pipeline defects (a): none found.** Every error in A traces to a model extraction error (b1, b2, b3), and the pipeline handled each as specified.

**Model extraction errors (b), not fixed:**
- **b1** (country dropped from the destination): 7 FP, on 2 documents (3 in pass 2).
- **b2** (address line taken as the destination): 3 FP.
- **b3, new:** a document total was returned on a page where it isn't printed, giving 3 FN via Needs review.
- **b4, A−P only:** a correct value was cited on the wrong page, giving 2 FN via Needs review.
- **A missed value on dev-19:** a printed destination returned as not on the page; no detection effect.
- **Line-item quantities returned without their unit:** field accuracy only, no detection effect (§3).

**Candidate changes, not proposed under the dev-iteration rule.** Two changes could plausibly remove these errors:
- A prompt change about totals, for b3.
- A reconciliation rule that sets aside an unverified value when a verified one exists, for b3.

Either would be a change made to improve A's score. The second would also weaken "never silently pick one of two conflicting values". They are reported, not proposed.

## 7. The dev-iteration rule

The pre-registered rule (§13): "Dev pass 3 runs only if dev pass 2 reveals new pipeline defects; it is never run to improve arm A's score. If A does not beat B after dev pass 2, that is reported as the pre-registered outcome." §14 adds: "Dev pass 3 is the last dev pass unless it reveals a new pipeline defect."

- **Dev pass 3 found no new pipeline defect (a).** Its errors are model extraction errors: b1, b2 and the new b3 (and b4 in A−P). The new ones are handled by the specified uncertainty and conflict rules (c).
- **By the rule, there is no dev pass 4.** The next step is Phase 4c, freezing the pre-registration, and it waits for your go-ahead.
- **The fixes did what they were for.**
  - a1 removed every truncation, and with it the 6 misses and the 8 lost A−P documents of pass 2.
  - a2 and the ablation-consistency fix were not exercised, because no page failed.
- **A vs B on dev:** +0.009 (CI −0.094 to +0.114). A does not beat B on dev, as already reported after dev pass 2. This is a dev observation, not the pre-registered held-out outcome, which is decided only by the single held-out run in Phase 7.

## 8. Threats specific to this pass

- **Small, overlapping dev split.** The dev split has 20 bundles and its categories overlap, so the intervals are wide.
- **Shared author.** The same author wrote the generator, prompts, baseline and this analysis (pre-registration §11).
- **Prompts tuned on dev.** The v2 prompt and schema were written after looking at dev pass 1 errors on these same bundles. Dev results therefore flatter the pipeline relative to held-out.
- **A−R is uninformative here.** With no invalid first attempt, A−R measures nothing on dev. On held-out it may differ.
- **Output headroom in A−P.** The largest A−P answer used 7,135 of 8,192 output tokens (87%). A longer held-out document could reach the limit. It would then be recorded as `output_truncated` and fail its document, never be accepted (a1). This is a risk for A−P on held-out, not a defect.
- **Model behaviour can change.** On dev-19, the same model, prompt and input gave a different destination answer at temperature 0 ("Port Valencia" in pass 2, none in pass 3). Answers can vary between passes, and the model-version checks cover only the changes Google exposes.
