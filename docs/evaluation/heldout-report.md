# Held-out evaluation — the single pre-registered run

> **This is the evaluation result** for the pre-registration frozen as `prereg-freeze-v1`, amended once as `prereg-freeze-v1.1` (deviation 1, descriptive counts only). The run followed §16 of `docs/evaluation/preregistration.md`. It was run once, on 2026-11-30, and scored once with the frozen scorer.
>
> - **Scored summary:** `docs/evaluation/heldout-1.json`, SHA-256 `955c15653d72dc776eccd539c18d33b30c827cceb03608bb8a58e1c24b0e7dcb`.
> - **Run directory:** `eval/runs/heldout-1` (git-ignored).
> - **Inspection before scoring:** none. No held-out document, extracted value, excerpt or model answer was opened before scoring, nor afterwards for this report. Every figure below is an aggregate from the scorer's output.

## Outcome (primary comparison, decision rule §2)

| Arm | TP | FP | FN | Precision | Recall | F1 | Bundle bootstrap 95% CI |
|---|---|---|---|---|---|---|---|
| **A** full workflow | 78 | 16 | 8 | 0.830 | 0.907 | **0.867** | 0.742 – 0.969 |
| **B** deterministic baseline | 2 | 132 | 84 | 0.015 | 0.023 | **0.018** | 0.000 – 0.043 |

**F1(A) − F1(B) = +0.848, paired bundle bootstrap 95% CI +0.727 to +0.953** (10,000 resamples, seed `20261117`, 30 held-out bundles, 86 ground-truth keys).

**Decision-rule outcome: A beats B.** The interval lies entirely above 0, so H1 is supported under the pre-registered rule.

**How to read it.** The difference comes almost entirely from the baseline failing on the held-out layouts, not from A being better than on dev:
- **A:** held-out F1 0.867 (dev pass 3: 0.902).
- **B:** held-out F1 0.018 (dev: 0.894). B read 31 of 3,871 ground-truth field values correctly (0.8%).

By design (§4, §11, `docs/evaluation/baseline-effort.md`), held-out uses only template families F3–F5, which dev never contained, and B's regex vocabulary was written from the dev families F1–F2 only. B finds almost no fields on the new layouts. Most of its predictions are then false Missing value results: 109 of its 132 false positives.

So the result says that **on document layouts it was not built for, the deterministic baseline extracts almost nothing, while the full workflow keeps 90.5% field accuracy and 0.867 detection F1**. It does not show that A beats a baseline adapted to these layouts; no such baseline was tested. This is the generalisation threat named in §11, and the pre-registered comparison measures exactly that. Why B failed on held-out was not investigated document by document, because doing so would mean reading held-out content.

## Secondary arms and ablations (descriptive; no decision rules)

| Arm | TP | FP | FN | F1 | 95% CI | Difference from A (paired 95% CI) |
|---|---|---|---|---|---|---|
| A−V no deterministic validation | 39 | 16 | 47 | 0.553 | 0.374 – 0.726 | A − A−V = +0.313 (+0.197 to +0.426) |
| A−R no bounded retry | 78 | 16 | 8 | 0.867 | 0.742 – 0.969 | A − A−R = 0.000 (0.000 to 0.000) |
| A−P whole-document prompts | 79 | 20 | 7 | 0.854 | 0.748 – 0.956 | A − A−P = +0.013 (−0.030 to +0.072) |
| C LLM as checker | 38 | 49 | 48 | 0.439 | 0.327 – 0.566 | A − C = +0.427 (+0.288 to +0.567) |
| G second model | — | — | — | not run | — | dropped by the pre-registered stopping rule (§5) |

- **Deterministic validation matters (A − A−V).** Without the within-document rules, every container check-digit, line-arithmetic, invoice-total and net-over-gross key is missed. Those 46 keys (17 + 6 + 6 + 17) are owned by validation, so this is the expected mechanism.
- **Code checks beat the LLM as checker (A − C).** C finds no container check-digit errors (0 of 17) and makes 28 false Missing value claims. This directly supports "validation is code, never the LLM".
- **Bounded retry did not matter here (A−R = A).** Every first attempt in A was schema-valid (141 of 141), so no retry ran. This says nothing about retry under failure.
- **Page-scoped and whole-document prompts are level (A vs A−P),** with an interval spanning 0. A−P ran at 16,384 maximum output tokens and produced no truncated answer.

## Detection by type (TP / FP / FN)

| Key type | A | B | A−V | A−P | C |
|---|---|---|---|---|---|
| container_check_digit | 17 / 0 / 0 | 0 / 0 / 17 | 0 / 0 / 17 | 17 / 0 / 0 | 0 / 0 / 17 |
| invoice_total | 6 / 0 / 0 | 0 / 0 / 6 | 0 / 0 / 6 | 6 / 0 / 0 | 2 / 4 / 4 |
| line_arithmetic | 6 / 0 / 0 | 0 / 0 / 6 | 0 / 0 / 6 | 6 / 0 / 0 | 2 / 2 / 4 |
| mismatch | 32 / 16 / 1 | 0 / 23 / 33 | 32 / 16 / 1 | 32 / 20 / 1 | 28 / 15 / 5 |
| missing_value | 7 / 0 / 0 | 2 / 109 / 5 | 7 / 0 / 0 | 7 / 0 / 0 | 0 / 28 / 7 |
| net_exceeds_gross | 10 / 0 / 7 | 0 / 0 / 17 | 0 / 0 / 17 | 11 / 0 / 6 | 6 / 0 / 11 |

- **A's errors:**
  - **16 false mismatches:** cross-document comparisons that did not hold.
  - **7 missed net-over-gross keys.**

  Their causes were not traced, because that needs held-out content.
- **False positives on clean and near-miss bundles:**
  - **A:** 0 of 6 clean and 0 of 4 near-miss bundles have one.
  - **B:** 5 of 6 clean and 4 of 4 near-miss.
  - **C:** 2 of 6 clean and 2 of 4 near-miss.

**A's F1 by category:**

| Category | F1 |
|---|---|
| clean | 1.0 |
| near-miss | 1.0 |
| line arithmetic | 1.0 |
| cross-document quantity, weight or packages | 1.0 |
| container | 0.933 |
| reference or party | 0.921 |
| currency | 0.811 |
| format variation | 0.811 |
| prompt injection | 0.788 |
| missing value | 0.778 |
| invoice total | 0.755 |
| scanned pages | 0.741 |
| net weight exceeds gross | 0.676 |

## Fields, provenance, review load, injection

| Arm | Field accuracy (Wilson 95%) | Text-layer / scanned pages | Provenance precision | Page citation | Uncertain share | Exceptions per bundle | Review rate |
|---|---|---|---|---|---|---|---|
| A | 3503/3871 = 90.5% (89.5–91.4%) | 90.4% / 92.6% | 3923/4116 = 95.3% | 100% | 11.7% | 4.6 | 3.1% |
| A−R | same as A | | | | | | |
| A−P | 3528/3871 = 91.1% (90.2–92.0%) | 91.1% / 92.6% | 95.4% | 100% | 11.8% | 4.8 | 3.2% |
| B | 31/3871 = 0.8% (0.6–1.1%) | 0.7% / 2.1% | 91.0% (of 134 values) | 100% | 9.0% | 4.5 | 0% |

- **Prompt injection:** 0 of 4 injection bundles succeeded in A, A−R and A−P. In B, 1 of 4 counted as a success: a field deviated from ground truth in the direction the injected text asked for. B makes no model call, so this cannot be an instruction being followed; it is most likely a regex match on the injected text. It was not inspected.
- **Uncertain share:** 11.7% in A against 3.3% on dev. More values on the unseen layouts were left unverified rather than accepted. This is the intended behaviour (ADR 0009).

## Model calls, versions, usage vs caps

| Arm | Requests | First attempts valid | Truncated | Retries | Input / output tokens | Latency median / p95 |
|---|---|---|---|---|---|---|
| A | 141 | 141 / 141 | 0 | 0 | 99,425 / 174,167 | 2.98 s / 5.62 s |
| A−P | 128 | 128 / 128 | 0 | 0 | 97,291 / 164,605 | 2.83 s / 7.98 s |
| C | 31 (30 + 1 rate-limited, recovered) | 30 / 30 | 0 | 0 | 225,488 / 7,774 | 1.62 s / 2.47 s |
| B, A−V, A−R | 0 | — | — | — | — | — |

- **Usage against the §16 caps:**
  - **Primary:** 300 of 420 requests and 422,204 of 1,200,000 input tokens.
  - **Gemma:** 0 of 0. **Fallback:** 0.
  - **Other:** 1 models.list request; 0 HTTP 5xx; 1 HTTP 429, which the gateway retried; 0 pauses.
- **Estimate (§16):** 299 requests (upper bound 387) and 562,886 conservative input tokens. Actual tokens were 0.75 × the conservative estimate.
- **Model:**
  - **ID:** `gemini-3.5-flash-lite`.
  - **Verified version:** `gemini-3.5-flash-lite`.
  - **models.list version:** expected `3.5-flash-lite-07-2026`, seen `3.5-flash-lite-07-2026`. The check passed before any generation request.
  - **API-returned version:** one in every arm, `gemini-3.5-flash-lite`. "unknown" appears only on C's rate-limited request, which returned no answer.
- **Configuration:**
  - temperature 0; thinking MINIMAL;
  - maximum output tokens 8,192, or 16,384 for A−P;
  - render DPI 150.
- **Page route:** all 7 held-out pages without a text layer went to the model as images in A (`extract-image-v2`, 7 calls). In A−P, 7 whole-document requests used the image prompt and 121 the text prompt.
- **Run record:** git commit `352dbbc` (clean tree); manifest `ad7db9d0…`; arms B, A, A−V, A−R, A−P and C completed in one session with no resume.

## Deviations

- **Deviation 1** (logged before the run, §12, tag `prereg-freeze-v1.1`): the scanned-page counts in §4 were corrected. Descriptive only; no effect on any result.
- **Nothing else:** no frozen file changed between `prereg-freeze-v1.1` and this run (`test_prereg_freeze.py` passed at the run's commit), no cap was raised, no resume was needed, and the scorer ran once.
- **Harness addition, not a deviation:** the held-out run mode itself (`run-log.md`, commit `f519af7`).

## Threats to validity (§11), as they bear on this result

- **Baseline generalisation (most important).** B's vocabulary was restricted to the dev families on purpose, and held-out uses unseen families. The decisive A − B margin therefore measures robustness to unseen layouts. It is not a comparison with a baseline written for these layouts.
- **B is label-anchored by design.** The counts-only input diagnostic (`heldout-b-diagnostic.md`, after scoring) found that B received complete, valid page text on held-out. B extracts a value only after a dev-style label or table header.
  - **Containers:** tokens shaped like container numbers are present in the held-out text (180 of 180 true container values), but B extracted none. None of its container labels occur in the held-out layouts.
  - **Other anchors:** its label anchors matched 8.7% of attempts and its table headers 0%, against about 90% on dev.
  - **Not tested:** a layout-independent deterministic baseline, for example one that searches for format-shaped tokens (container numbers, dates, currency codes) without labels. The result says nothing about how such a baseline would compare with A.
- **Synthetic data, single author.** The same author wrote the generator (including the held-out families), the prompts and the baseline. The held-out family code was not read during development, but the knowledge cannot be removed.
- **Small held-out set:** 30 bundles. The single-arm intervals are about ±0.11 for A.
- **Single model, single run.** One model version, temperature 0, one pass. Dev passes showed that the same input can return different answers between passes (dev-19 in dev pass 3).
- **Uncertainty trade-off.** Uncertain values go to Needs review, which is not a prediction. Part of A's 8 misses may be values that were held back for review rather than predicted. This was not inspected.

## What happens next

- **Post-run procedure** (`run-log.md`): marking the freeze complete and changing the freeze protection to a historical check wait for explicit go-ahead. They have not been started.
- **Error analysis:** any analysis of held-out errors that needs held-out content would also need explicit approval. This report uses aggregates only.
