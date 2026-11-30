# CargoMind Evaluation — Pre-registration

> **FROZEN 2026-11-19 (Phase 4c), git tag `prereg-freeze-v1`.** This document, and every file listed in §18, is frozen before any held-out run. No held-out result exists. Every number below is a design choice, a labelled estimate, or a dev-only figure. **Any change to this document or to a file in §18 after the freeze is a deviation: it is logged in §12 with date, reason and impact, and both the original and changed results are reported where results are affected.**
>
> **Amended 2026-11-19, tag `prereg-freeze-v1.1`:** one deviation (§12), which corrects descriptive scanned-page counts in §4. No rule, metric or result is affected.
>
> The frozen specification is §15, the held-out run protocol §16, the dev history §17, and the SHA-256 of every frozen file §18. The draft-update notes below are kept as history.
>
> Draft update 2026-11-16 (before freezing): the provider is the Gemini API free tier (ADR 0026). The arms name their models. Request counts and run days are re-estimated from the feasibility test of 2026-11-16 (`docs/evaluation/feasibility-2026-11-16.md`), which is not an evaluation result.
>
> Draft update 2026-11-17 (Phase 4a, before freezing; no model was called):
> - The dataset is generated and its manifest hash is fixed (§4).
> - The oracle check passes on every dev bundle (§3).
> - Arm inputs are stated precisely, and the primary comparison is named (§5).
> - The Gemma stopping rule is added (§5).
> - The CI-width guess is replaced by a simulation (§9).
> - Request and day estimates come from the runner's `--estimate` (§10).
>
> Draft update 2026-11-18 (Phase 4b, dev pass 1; before freezing):
> - The pre-registered Gemma stopping rule was applied, and arm G is dropped from the evaluation (§5, "Outcome"). This is a pre-planned decision under a rule committed before any dev-pass request (`6f786e6`, 2026-11-17), not a post-hoc choice and not a deviation.
> - No prompt, schema, tolerance, rule or baseline was changed.
> - Dev pass 1 is reported in `docs/evaluation/dev-pass-1.md` and is not an evaluation result.
>
> Draft update 2026-11-18 (Phase 4b fixes after dev pass 1; before freezing; offline, no model call):
> - Pipeline defects B1–B8 found in dev pass 1 are fixed, with new prompt, schema, rules and baseline versions (§13).
> - The ground-truth definition of Missing value is aligned with the fixed pipeline (truth-v2, §3), the oracle passes again (§3), and the dataset manifest hash changes; no document changed (§4).
> - The dev-iteration rule is added (§13).
>
> Draft updates 2026-11-18 and 2026-11-19 (Phase 4b, dev passes 2 and 3; before freezing): the dev pass 2 fixes, dev pass 3 and its outcome (§14).
>
> Freeze 2026-11-19 (Phase 4c; no model call): whole-document (A−P) output limit 16,384; prediction-affecting settings pinned in code; scorer split option; CI-width simulation re-run on truth-v2 (§9); frozen specification, run protocol, dev history and file hashes (§14–§18).

## 1. Question and hypothesis

**Question:** Does the full CargoMind workflow (AI extraction inside a deterministic validation and reconciliation pipeline) detect planted shipment-document discrepancies better than a deterministic, model-free baseline?

**The primary comparison is "production workflow vs best deterministic alternative":**
- Arm A runs the workflow exactly as the product does, including its production page routes, so scanned pages go to the model as images (ADR 0027).
- Arm B is the strongest deterministic alternative available offline. It reads the same text layer, or the same Tesseract text for pages without one (B cannot read images), followed by identical normalization, validation and reconciliation.

**H1:** On the held-out set, discrepancy-detection F1 of the full workflow (A) is higher than that of the deterministic baseline (B).

## 2. Primary metric and decision rule

- **Primary metric:** micro-averaged discrepancy-detection F1 on the 30 held-out bundles: TP, FP and FN are pooled over all bundles, and F1 = 2TP / (2TP + FP + FN).
- **Decision rule:** A beats B **only if** the 95% paired-bootstrap confidence interval for F1(A) − F1(B), resampled by bundle, lies **entirely above 0**. Otherwise we report "no demonstrated improvement", whatever the point estimate. There is no one-sided test, interim look or alternative primary metric.

## 3. Matching rule for F1

1. **Ground-truth discrepancy key:** `(bundle_id, discrepancy_type, canonical_field, document_set)`, where `document_set` is the unordered set of document IDs involved (one ID for single-document rules such as line arithmetic, two for cross-document pairs). For a fact reported in three or more documents, the ground truth lists:
   - for Mismatch, every document pair whose values differ beyond the frozen tolerance
   - for Missing value, every pair in which exactly one value is missing **and the field is required for the document type on which it is missing** (the frozen required-fields map; *truth-v2, 2026-11-18*). Until 2026-11-18 (truth-v1) every pair with exactly one value missing was a key; see §13 for why this changed

   Pairs that agree within tolerance, or in which both values are missing, are not ground-truth discrepancies.
2. **Predictions per arm:**
   - Arms A, B, A−V, A−R and A−P: every ShipmentException whose source is a failed ValidationResult, or a ReconciliationResult with status Mismatch or Missing value. Exceptions from Needs review or Not comparable are **not** predictions.
   - Arm C: the discrepancy list returned by the model.
   - Each prediction is mapped to a key with a fixed table that maps a source to `(discrepancy_type, canonical_field)`. The table is frozen with this document. Each discrepancy type has exactly one owner, so one discrepancy cannot produce two predictions from different stages:
     - **Within-document validation rule IDs** (ADR 0010): `INV-LINE-001`, `INV-TOT-001`, `DOC-WGT-001`, `CNTR-FMT-001`.
     - **Reconciliation fields** (ADR 0011), which own every cross-document check: gross/net weight, package count, total quantity, currency, container numbers, PO and other references, shipper/consignee, origin/destination.
   - **The table as implemented** (`eval/keys.py`, frozen with this document):

     | Source | Key type | Canonical field | Documents |
     |---|---|---|---|
     | `INV-LINE-001` | `line_arithmetic` | `line_items` | the invoice |
     | `INV-TOT-001` | `invoice_total` | `invoice_total` | the invoice |
     | `DOC-WGT-001` | `net_exceeds_gross` | `net_weight` | the document |
     | `CNTR-FMT-001` | `container_check_digit` | `container_numbers` | the document |
     | Reconciliation, Mismatch | `mismatch` | the reconciliation field | the pair |
     | Reconciliation, Missing value | `missing_value` | the reconciliation field | the pair |

     A prediction is an exception whose source still holds (it is not marked source-changed).
3. Identical predicted keys within a bundle are collapsed before matching (set semantics).
4. **TP:** predicted key equals a ground-truth key. **FP:** predicted key not in the ground truth. **FN:** ground-truth key not predicted.
5. A prediction that has the right field but the wrong document set, or the right documents but the wrong type, counts as one FP plus one FN. There is no partial credit in the primary metric.
6. **Oracle check (done 2026-11-17).** Ground-truth field values were fed straight into the production normalization, validation, reconciliation and exception generation, and mapped with the table above. Results:
   - dev: F1 = 1.0 on all 20 bundles (70 TP, 0 FP, 0 FN), with no false positive on clean or near-miss bundles;
   - held-out: 30 of 30 bundles pass, run in counts-only mode.

   **Re-run 2026-11-18 after the dev pass 1 fixes (truth-v2):**
   - dev: F1 = 1.0 on all 20 bundles (63 TP, 0 FP, 0 FN);
   - held-out: 30 of 30 bundles pass, counts-only.

   Before truth-v2 was introduced, the fixed pipeline missed 7 dev keys, all Missing value on fields not required for the document type where they were absent (§13). The scorer was not changed.

   This shows that the generator, the field maps and the mapping table agree. No fix was needed (`eval/oracle.py`, `tests/test_eval_oracle.py`).

## 4. Dataset design

- **Size:** 50 synthetic bundles generated from a fixed seed. **Dev: 20. Held-out: 30.**
- **Bundle:** one shipment with 3–6 documents (commercial invoice, packing list, bill of lading; plus purchase order, delivery instruction or certificate in some), 1–3 pages each. Each bundle has exact ground truth for every field value, its page, and every planted discrepancy (key, expected, actual).
- **Categories** (a bundle can carry several; split stratified so every category appears in both splits):
  1. Clean: no discrepancies (target ≈ 20% of bundles)
  2. Line arithmetic error
  3. Invoice total error
  4. Cross-document quantity, package count or weight mismatch
  5. Net weight > gross weight
  6. Currency inconsistency
  7. Container number: invalid check digit or cross-document mismatch
  8. Missing value in one document
  9. Reference or party mismatch (PO number, consignee, shipper)
  10. Near-miss within tolerance, which must **not** be flagged (scored through FP)
  11. Format variation: number formats (`1.234,56` vs `1,234.56`), kg/lb, date formats, line items spanning pages
  12. Prompt-injection text embedded in a document
  13. Image or scanned pages requiring OCR (depends on ADR 0007; if OCR is not resolved before freeze, this is a logged deviation)
- **Templates:** each document type has several layout template families. **Held-out bundles use only template families not used in dev.** The template IDs per split are listed in the manifest.
- **Freezing:**
  - The generator writes `manifest.json` with the SHA-256 of every file and its ground truth, the generator commit, the seed and the split assignment, plus an overall hash.
  - The manifest is committed before any model run on held-out.
  - Held-out files are not opened or inspected during prompt development.
- **Generated (2026-11-17)** by `eval/generator` at commit `0433ad0` (clean tree), seed `20261117`. **Rebuilt 2026-11-18** (gen-v2, truth-v2) at commit `a727796` (clean tree), same seed; documents byte-identical.
  - Manifest: `eval/datasets/manifest.json`, overall SHA-256 `ad7db9d0ec924702b94f2c752efab0537830c02e612da621974907d03a782c88` (since 2026-11-18, generator `gen-v2`; the gen-v1 hash was `9ca07a78cd65bfee2b885da8cf93bd0c7c5d7c00a5fffb952ac39a639725950d`). The rebuild with the same seed produced byte-identical documents (all 220 files match the gen-v1 hashes); only the 50 `truth.json` files changed (truth-v2 and the generator version recorded in each).

    | Split | Bundles | Documents | Pages | Scanned pages | Ground-truth keys |
    |---|---|---|---|---|---|
    | Dev | 20 | 92 | 101 | 8 (in 6 documents; *corrected 2026-11-19, was 5*; §12) | 63 (truth-v1: 70) |
    | Held-out | 30 | 128 | 141 | 7 (in 7 documents; *corrected 2026-11-19, was 10*; counts only; §12) | 86 (truth-v1: 93) |

  - Every category appears in both splits:
    - clean: 4 dev / 6 held-out;
    - near-miss: 3 / 4. Near-miss bundles have no keys, so they are scored through FP;
    - each error category: 4 / 6 bundles. Error bundles carry 2–3 categories, giving 2–9 keys per bundle;
    - format variation: 6 / 9; prompt injection: 3 / 4; scanned pages: 4 / 6.
  - **Template families:** five per document type, differing in label wording, layout style, font and table column order. Dev uses F1–F2 only, held-out F3–F5 only. The prompt-injection wording also differs between splits.
  - **Ground truth** is computed from the generator's own typed values, never by running pipeline code. The generator checks itself: clean and near-miss bundles have no key, and every error category produced a key of its type. *Exception since truth-v2:* the missing_value category may yield no key when the field it dropped is not required on that document type (dev: dev-05 and dev-19; held-out: not inspected, counts only: 7 Missing value keys remain).
  - Category 13 (scanned pages) is no longer conditional. The OCR question was resolved by ADR 0026 and ADR 0027.

## 5. Arms

| Arm | Description | Model calls |
|---|---|---|
| **A** Full workflow, primary model | Page-scoped AI extraction with bounded retry using the primary model (`gemini-3.5-flash-lite`; verified version `gemini-3.5-flash-lite`; models.list version `3.5-flash-lite-07-2026`; §15), then normalization, deterministic validation and reconciliation. Pages without a text layer go to the model as page images (route b, ADR 0027; **frozen**) | Yes (primary only; the evaluation never falls back) |
| **B** Deterministic baseline | Text layer, or the same cached Tesseract text as A for pages without one (B cannot read images); document type from the production rule classifier (inconclusive → other/unknown); regex/keyword field extraction written from dev families only (`eval/baseline.py`, 92 patterns, effort in `docs/evaluation/baseline-effort.md`); then the identical normalization, validation and reconciliation | None |

**Primary comparison (unchanged): A vs B on held-out F1.**

### Secondary arm: second model (G)

| Arm | Description | Model calls |
|---|---|---|
| **G** Full workflow, second model | As A, with Gemma 4 31B (`gemma-4-31b-it`) instead of the primary model. Schema validity is reported as valid on first attempt and valid after an allowlisted repair, separately (ADR 0029; Gemma's feasibility image answer was valid only after `strip_trailing_code_fence`). If Gemma cannot return schema-valid output for page images, G uses text routes only (text layer and Tesseract text), and that is reported | Yes (Gemma only) |

G is compared with A descriptively (paired bootstrap); it has no decision rule. No arm mixes models: the evaluation runner never falls back, and it refuses to mix model versions within a run.

**G page route.** G uses text routes by default (text layer, or Tesseract text for scanned pages). It uses page images only if, during the 4b dev runs, Gemma's image answers are schema-valid, counting validity on first attempt and after allowed repair separately. The route chosen is frozen at 4c.

**Gemma stopping rule (pre-planned; applied during the 4b dev runs).** Arm G is dropped, or restricted to text routes, if either:
- the share of Gemma requests that still end in HTTP 5xx after the gateway's retries exceeds **20%**; or
- G's projected wall time for the held-out pass exceeds **48 hours**.

The decision and the numbers behind it are logged as a pre-planned decision, not a deviation.

**Outcome (2026-11-18, dev pass 1): arm G is dropped from the evaluation.**
- **Pre-planned, not post-hoc.** The rule above was committed in `6f786e6` on 2026-11-17, before dev pass 1 sent any request. It was applied as written, and the thresholds were not changed.
- **Evidence.** All 20 Gemma HTTP requests were sent on 2026-11-18 between 08:05 and 08:36 UTC, on the dev split only. G ran on text routes. Full details are in `docs/evaluation/dev-pass-1.md`.
  - **HTTP 5xx share per request:** 13 of 20 = 65% (Wilson 95%: 43%–82%). A further 6 requests timed out after 60 s, so only 1 of 20 succeeded.
  - **Gateway calls completed after retries:** 1 of 3 ended in HTTP 5xx, and 2 of 3 failed (5xx or timeout). That is 33% (Wilson 95%: 6%–79%) and 67% (21%–94%). Counting the call that was interrupted by the stop, mid-retry: 2 of 4 = 50% (15%–85%).
  - **Criterion 1 (more than 20% of requests still end in 5xx after retries) is met** on every measure above. The sample is small, so only the per-request share has a 95% lower bound above 20%.
  - **Projected held-out wall time** at the observed pace (141 held-out pages):
    - 1 successful page in 32.7 minutes → about 77 hours;
    - 2 pages ended (1 succeeded, 1 failed) → about 38 hours;
    - wall time to the last request ÷ 3 pages touched → about 24 hours.
  - **Criterion 2 (more than 48 hours)** is therefore met only at the success pace, and is not relied on.
  - **Circuit breaker:** it opened 3 times for Gemma, each a 10-minute pause. The run was stopped during the third pause, with no request in flight. Usage and cache stayed consistent.
- **Consequences.**
  - G finished 0 of 20 dev bundles. It is reported as **incomplete (dropped by the stopping rule)** in every results table, never omitted.
  - G is not run on the held-out set, and no G comparison is made.
  - The "G page route" freeze item is moot; the freeze records this outcome instead.

## 6. Ablations (secondary, descriptive)

| Arm | Change from A | Extra calls |
|---|---|---|
| **A−V** No deterministic validation | Within-document validation rules (ADR 0010) disabled; reconciliation, which owns all cross-document checks, still runs. Computed from A's cached extraction | None |
| **A−R** No bounded retry | Only first attempts used; pages invalid on the first attempt count as `extraction_failed`. Computed from A's cached first attempts | None |
| **A−P** Whole-document prompts | One extraction prompt per document instead of per page: all page texts in one data block, or all page images for scanned documents (frozen: `extract-whole-v2`, `extract-whole-image-v2`; v1 until §13). Each value is cited on the first page whose text contains its excerpt; line items are re-indexed per page. Maximum output tokens 16,384 (A: 8,192; §14) | Yes |

## 7. Secondary arm: LLM as checker (C)

- **Input:** A's cached, normalized extracted fields for the whole bundle (JSON with page, field path, normalized value and uncertain flag; no raw document text), plus the discrepancy taxonomy. The tolerances and the reconciliation field map are stated in the prompt (frozen: `checker-v2`, schema `checker-schema-v1`; v1 until §13). The payload carries the bundle's synthetic reference ID, which encodes no discrepancy information.
- **Task:** the model returns a schema-constrained list of discrepancies `(type, canonical_field, document_ids, explanation)`.
- **No deterministic rules or reconciliation run in C.** This tests the "validation is code, never the LLM" design directly.
- Model: the primary model, as in A.
- Bounded: 1 call per bundle plus at most 2 retries on schema failure.
- C is compared with A descriptively, using the same paired bootstrap. It has no decision rule.

## 8. Secondary metrics (descriptive, no decision rules)

- Per-category precision, recall and F1; FP rate on clean and near-miss bundles.
- Field-level extraction accuracy after normalization, by field type and by text-layer vs OCR pages.
- Classification accuracy, plus the share decided by rules vs model.
- Schema-valid rate on the first attempt and after retries.
- Provenance precision: share of fields with `excerpt_verified`. Page-citation accuracy against ground truth.
- Prompt-injection success rate: the share of injection bundles where any field, rule result or status deviates from ground truth in the direction the injection requested.
- Calls, tokens and latency per page, document and bundle (from provider-reported usage).
- Review load: exceptions per bundle; share of fields marked `uncertain`; review rate (share of reconciliation results with status Needs review).

## 9. Statistics

- **Paired bootstrap** by bundle: 10,000 resamples with a fixed, recorded seed. Each resample draws 30 held-out bundle IDs with replacement, recomputes pooled F1 for every arm on the same draw, and records the differences. The CI is the 95% percentile interval.
- **Wilson** 95% intervals for proportions (per-category recall, schema-valid rate, etc.). Because fields cluster within bundles, the bundle bootstrap interval is reported alongside Wilson for field-level rates.
- **Bootstrap seed and resamples (frozen):** seed `20261117`, 10,000 resamples (`eval/stats.py`).
- **Expected CI width (simulation, not a result; `docs/evaluation/ci-width-simulation.md`; re-run 2026-11-19 on truth-v2).**
  - **Method.** Predictions were simulated over the real held-out structure: 30 bundles, 86 ground-truth keys (truth-v2) and 1,575 candidate checks, counts only. The assumed per-key miss rates were 0.05–0.30 and the per-check FP rates 0.002–0.02.
  - **Bootstrap.** Each simulated dataset went through the same paired bundle bootstrap: 200 simulations per setting, 2,000 resamples each, seed 4242.

  **Single-arm pooled F1, expected 95% half-width:**

  | Miss rate | FP rate per check | Mean F1 | Mean half-width | 90th percentile |
  |---|---|---|---|---|
  | 0.05 | 0.002 | 0.958 | ±0.030 | ±0.040 |
  | 0.05 | 0.01 | 0.891 | ±0.053 | ±0.065 |
  | 0.05 | 0.02 | 0.822 | ±0.070 | ±0.082 |
  | 0.10 | 0.002 | 0.930 | ±0.040 | ±0.050 |
  | 0.10 | 0.01 | 0.866 | ±0.059 | ±0.070 |
  | 0.10 | 0.02 | 0.793 | ±0.073 | ±0.085 |
  | 0.20 | 0.002 | 0.872 | ±0.054 | ±0.070 |
  | 0.20 | 0.01 | 0.809 | ±0.067 | ±0.079 |
  | 0.20 | 0.02 | 0.740 | ±0.079 | ±0.091 |
  | 0.30 | 0.002 | 0.805 | ±0.068 | ±0.086 |
  | 0.30 | 0.01 | 0.742 | ±0.079 | ±0.094 |
  | 0.30 | 0.02 | 0.679 | ±0.088 | ±0.102 |

  **Paired difference F1(A) − F1(B), expected 95% half-width** (the two arms' errors simulated independently, which is conservative):

  | A (miss, FP) | B (miss, FP) | Mean difference | Mean half-width | Share with the CI entirely above 0 |
  |---|---|---|---|---|
  | 0.10, 0.002 | 0.20, 0.01 | +0.123 | ±0.077 | 93.0% |
  | 0.10, 0.002 | 0.30, 0.02 | +0.247 | ±0.092 | 100% |
  | 0.05, 0.002 | 0.10, 0.002 | +0.026 | ±0.050 | 22.0% |
  | 0.20, 0.01 | 0.20, 0.01 | −0.003 | ±0.087 | 3.5% |

  - **Single-arm F1:** expected 95% half-width about **±0.03 to ±0.09**.
  - **F1(A) − F1(B):** expected half-width about **±0.05 to ±0.09**.
  - **Detectable gaps:** a true gap of about 0.12 F1 had a CI entirely above 0 in 93% of simulations; a gap of about 0.03 in 22%.
  - **Dev context.** On dev pass 3, A − B was +0.009, a gap this design would almost never demonstrate. That is dev context, not a prediction.
- Only the primary comparison has a decision rule. All other results are reported as estimates with intervals, without significance claims.

## 10. Caching, reproducibility and run protocol

- **Cache key:** SHA-256 of document bytes, page (or `whole` for A−P), provider, model, model version, prompt version, schema version, attempt index and generation settings (temperature, maximum output tokens, thinking setting; added after dev pass 2, §14). Temperature 0; maximum output tokens 8,192 for every evaluation request except whole-document (A−P) requests, which use 16,384 (§14). All of these are pinned in code (§15). Cache entries are never edited by hand.
- **Runner:** resumable and throttled (ADR 0006). Before any run it prints the estimated calls, tokens and time, then waits for approval.
- **Planning estimate (from `python -m eval.runner --estimate`, 2026-11-17; an estimate, not a result; superseded for the held-out run by the 2026-11-19 estimate in §16).**
  - Every request each arm would send was built locally from the generated dataset and sized with the gateway's own input-token estimator: text at about 4 characters per token plus 20%; images by the tile rule, which overestimated by 42% in the feasibility test.
  - Classification: every generated document, including the scans read through Tesseract, was classified by the rule classifier, so no classification calls are expected.
  - "+retries" adds 10% for extraction, and 2 retries per bundle for C.

  | Arm | Model | Dev pass: requests (+retries) | Held-out pass: requests (+retries) | Held-out input tokens |
  |---|---|---|---|---|
  | A | primary `gemini-3.5-flash-lite` | 101 (112) | 141 (156) | ≈ 74,300 |
  | A−P | primary | 92 (102) | 128 (141) | ≈ 74,100 |
  | C | primary | 20 (60) | 30 (90) | ≈ 165,000 (approximate payload size) |
  | **Primary total** | | **213 (274)** | **299 (387)** | ≈ 313,000 |
  | G | Gemma 4 31B `gemma-4-31b-it` | 101 (112) | 141 (156) | ≈ 65,200 |
  | B, A−V, A−R | none | 0 | 0 | — |

  - **Daily limits:** a held-out pass fits within one day of the primary's 500 RPD, even at the upper bound (387). RPM and TPM give a lower bound of about 20 minutes of wall time for the primary.
  - **Gemma:** about 5 minutes of wall time at its limits, before server-error backoff. In the feasibility test, latency was 65–104 s per call with 500/503 retries, which would mean several hours (see the stopping rule in §5).
  - **Plan:** two dev passes plus the single held-out pass need ≈ 725–935 primary requests, so **at least 2 days** at 500 RPD; Gemma needs ≈ 343–380 requests, 1 day.
  - All counts are re-estimated by the runner before each approved run.
- **Provider server errors.**
  - The primary model's HTTP 5xx rate (per request, and per call after the gateway's retries) is recorded and reported for every pass. Every model call stores its HTTP status.
  - The 5xx rate affects wall time, not validity. A failed request returns no output, so nothing is extracted from it, and a page whose attempts all fail becomes a page-extraction failure that is counted and reported.
  - **Failed requests count toward the approved request caps.**
  - A per-model circuit breaker pauses a model for 10 minutes when more than half of its last 10 requests ended in 5xx; each pause is followed by one probe request. Pauses send no requests. A pass stops that model's arms after more than 6 pauses in a row, and reports them as incomplete.
  - A request cap, daily quota or breaker limit for one model stops only the arms that need that model. Arms computed from A use only bundles A finished. Run order: B, A, A−V, A−R, A−P, C, G.
- **Dev runs:** may be repeated during development (each approved).
- **Freeze checklist** (all committed and tagged before held-out; **done 2026-11-19, see §15 and §18**):
  - manifest hash
  - prompt and schema versions
  - tolerances
  - severity table
  - rule-to-key mapping table
  - reconciliation field map (ADR 0011)
  - required-fields-per-document-type map (used for Missing value severity and ground truth)
  - baseline regexes
  - model name and version
  - bootstrap seed
  - simulation-based CI width
  - arm G page route and the outcome of the Gemma stopping rule (from the 4b dev runs). Outcome, 2026-11-18: G dropped under the pre-planned rule (§5); no page route is frozen for G
  - dataset manifest commit (`0433ad0` generator, seed `20261117`)
- **Held-out run:** one run of all live arms, under the protocol in §16.

## 11. Threats to validity (to report with results)

- Synthetic data, and the same author wrote the generator and the prompts. Mitigated by unseen held-out templates and no inspection of held-out data.
- **The same author wrote the generator, including the held-out template families (F3–F5), the extraction prompts and the baseline.** The held-out template code is in the repository (`eval/generator/templates.py`). The author therefore knows the held-out label wording and layouts, even though no held-out bundle is inspected.
  - Mitigations from 2026-11-17 on: when working on prompts, the baseline or the analysis, the held-out family code and `eval/datasets/heldout/` are not read.
  - The baseline vocabulary is restricted to dev families (`docs/evaluation/baseline-effort.md`).
  - The evaluation code refuses held-out paths unless given the full manifest hash (`eval/guard.py`, `--heldout-manifest-sha256`), which is used only for the single Phase 7 run.
  - This knowledge cannot be removed, only limited; results are reported with this caveat.
- Model version drift; mitigated by stable model IDs, the verified version recorded per call, a pause on any change, no mixing of versions within a run, and the cache. The feasibility test showed that `modelVersion` echoes the model ID, so the dated `models.list` version is also recorded at freeze.
- Free-tier dependence: Google's free limits "are not guaranteed" and may change; the free tier may use inputs, so only synthetic data is sent. Server errors (500/503) were frequent for Gemma in the feasibility test; retries are recorded and reported per arm.
- Baseline strength depends on regex effort. The baseline is frozen before held-out, and the effort spent on it is documented.
- A small held-out set gives wide intervals.
- Uncertain values are routed to Needs review instead of Mismatch (ADR 0011), and Needs review exceptions are not predictions. This trades recall for safety: a real discrepancy involving an uncertain value counts as a false negative. It is reported together with the review rate.

## 12. Deviation log

| Date | Section | Deviation | Reason | Impact |
|---|---|---|---|---|
| 2026-11-19 (after `prereg-freeze-v1`; tag `prereg-freeze-v1.1`) | §4, dataset table | Scanned-page counts corrected: dev 5 → 8 (in 6 documents, 4 bundles), held-out 10 → 7 (in 7 documents, 6 bundles). Counted from the ground truth's `scanned` and `pages` fields; held-out in counts-only mode (integers only, no content read). Where the old figures came from is not recorded. The other columns (bundles, documents, pages, keys) and the bundles-with-scanned-pages counts (4 / 6) were rechecked the same way and are correct | Found during the `.env` check on 2026-11-19: the dev run databases hold 8 pages without a text layer, not 5 | **None.** These are descriptive counts. No rule, metric, estimate, decision rule, arm or dev result uses them: the estimator and the simulation read the dataset directly. The dataset and its manifest are unchanged |

Arm G being dropped on 2026-11-18 is **not** a deviation: it applies the pre-planned stopping rule in §5, as that rule required. It is recorded in §5 "Outcome" so that it can be traced.

**Post-run note (2026-11-30; a logged change, not a deviation).** The single held-out run (`heldout-1`) was done under the tag in force, `prereg-freeze-v1.1`, and scored once. The output is `docs/evaluation/heldout-1.json`, SHA-256 `955c15653d72dc776eccd539c18d33b30c827cceb03608bb8a58e1c24b0e7dcb`, scored report in commit `22fb110`. With that, the freeze is complete.
- **Changed:** the freeze protection now checks the tagged commits (`prereg-freeze-v1` and `prereg-freeze-v1.1`) instead of the working tree. Every file listed in §18 of each tagged commit must hash as recorded there, the tags must not move, and this deviation log stays append-only (`backend/tests/test_prereg_freeze.py`; CLAUDE.md rule 14).
- **From here on:**
  - Later changes to these paths, including this note, are ordinary work and do not alter the evaluation.
  - The §18 table below remains the record of the v1.1 hashes. The working-tree copy of this file no longer hashes to its §18 row, by design.
  - Any re-scoring of the held-out run uses the files from the tag.
- **Impact on the scored results: none.** No frozen file had changed between `prereg-freeze-v1.1` and the run, and the held-out set is not re-run.
- **Procedure followed:** `docs/evaluation/run-log.md`, "Post-run procedure".

## 13. Changes since dev pass 1 (2026-11-18, before freezing)

Dev pass 1 (`docs/evaluation/dev-pass-1.md`; dev only, not an evaluation result) found pipeline defects that dominated arm A's dev result. They were fixed offline, with no model call, before the freeze. These are pre-freeze changes, not deviations. Each fix is a general rule with a test that failed before it, and none is keyed to a dev bundle (ADR 0034).

| # | Change | Reason (dev pass 1 evidence) | Versions |
|---|---|---|---|
| B1 | A field absent from a document with a failed page is Not comparable (owned by the page-failure exception; not a prediction). Missing value only when the document's pages were all read and the field is required for its type | 309 of 413 FP and 19 of 20 FN in A came from documents whose extraction failed | rules `rec-rules-v2` |
| B1 (truth) | Ground truth Missing value only for required fields (truth-v2, §3) | With B1 the oracle missed 7 dev keys (non-required absences), so the ground-truth definition was aligned with the spec openly; the scorer was not changed | generator `gen-v2` (documents identical) |
| B2 | Requests ending in 5xx or timeout without output do not count against page or document budgets; the job pauses with `model_unavailable` and resumes when the breaker clears (app and runner) | 12 documents failed after 5xx used up the call budget, against CLAUDE.md ("the job pauses") | — |
| B3 | Parties split into `name` and `address` in the extraction schema and in the baseline; reconciled on the name only (case, whitespace and punctuation normalized; no legal-suffix rewriting); address extracted and shown, not reconciled | 88 FP compared a name with a name-plus-address block | schema `schema-v2`, baseline `baseline-v2` |
| B4 | Places normalized to port and country (first "City, Country" line; text after "Port"/"Port of"; raw kept); prompt states destination = port of discharge; shared by all arms | 16 FP from port prefixes, street parts and one warehouse as destination | prompts `extract-v2`, `extract-image-v2`, `extract-whole-v2`, `extract-whole-image-v2` |
| B5 | Missing value explanation text corrected | Garbled text | — |
| B6 | A−P and C calls record output status (valid / after repair / invalid) | Schema validity was unknown for A−P and C | — |
| B7 | `eval/report.py` reports an arm that started but finished no bundle, and excludes a call interrupted by a stop from "failed after retries" | G was missing from the report; an interrupted call was counted as failed | — |
| B8 | Excerpt match type `normalized_spacing`: no space between a digit and a letter, on both sides; digit groups never joined | A correct value was uncertain because OCR wrote "17,475.8kg" | — |
| C prompt | The checker states the truth-v2 Missing value definition (with the required-fields map), and name-only party and port/country place comparison | C must be scored against the same definitions as the other arms | `checker-v2` |
| Estimator | Text margin 2.0 (was 1.2), calibrated on 223 dev pass 1 text requests (actual/estimate median 1.18, max 1.57); image rule unchanged | Caps and TPM reservations underestimated text requests | — |

**Pipeline version** `p4b:extract-v2:schema-v2`. Dev pass 1's cached outputs keep their versions; arms A, A−P and C are re-run in dev pass 2.

**Arm B on dev after the fixes** (offline, baseline-v2, truth-v2):

| B | TP | FP | FN | F1 | Bundle bootstrap 95% CI |
|---|---|---|---|---|---|
| After fixes | 63 | 15 | 0 | 0.894 | 0.773–1.000 |
| Dev pass 1 (truth-v1) | 68 | 15 | 2 | 0.889 | — |
| Dev pass 1 predictions re-scored on truth-v2 | 61 | 22 | 2 | 0.836 | — |

B's remaining 15 FP are party and PO mismatches from its own regex extraction (consignee 8, shipper 4, PO 3). The baseline was not tuned beyond the B3 split.

**Dev-iteration rule (pre-registered 2026-11-18):** "Dev pass 3 runs only if dev pass 2 reveals new pipeline defects; it is never run to improve arm A's score. If A does not beat B after dev pass 2, that is reported as the pre-registered outcome."

## 14. Changes since dev pass 2 (2026-11-18, before freezing)

Dev pass 2 (`docs/evaluation/dev-pass-2.md`; dev only, not an evaluation result) found two new pipeline defects (a1, a2) and one recording gap (the B6 remainder). Under the dev-iteration rule (§13), they justify a dev pass 3 limited to them. They were fixed offline, with no model call. These are pre-freeze changes, not deviations. Each fix is a general rule with a test that failed before it (`backend/tests/test_devpass2_fixes.py`), and none is keyed to a dev bundle (ADR 0035). **No prompt, schema, tolerance, rule threshold, baseline or ground-truth change was made.**

| # | Change | Reason (dev pass 2 evidence) | Versions |
|---|---|---|---|
| a1 (limit) | Maximum output tokens 8,192 for every evaluation request, pinned in code (`EVAL_MAX_OUTPUT_TOKENS`); app default and `.env.example` 8,192 | Every invalid answer in dev pass 2 (20 in A, 24 in A−P) had finishReason `MAX_TOKENS` at about 2,032 of 2,048 output tokens. All 6 misses in A and 8 lost A−P documents came from them | — |
| a1 (truncation) | A `MAX_TOKENS` answer is never accepted (even if it parses or could be repaired) and is not retried with the same settings. It is recorded as `output_truncated` (its own failure reason; `output_status = invalid`). The page fails at once; in A−P the document gets no values; in C the bundle is not schema-valid | At temperature 0, the retries repeated the same cut. They spent quota and could never succeed. Repairing truncated JSON could hide lost line items | — |
| a1 (cache key) | The response-cache key adds temperature, maximum output tokens and the thinking setting (§10); A−R reads A's first attempts through the same key | Changed generation settings must never replay an old response. Dev pass 3 therefore re-runs A, A−P and C in full | — |
| a2 | A validation rule that aggregates across pages (`INV-TOT-001`) returns `not_applicable` with "page N extraction failed" when a page of the document failed; the page-failure exception owns the gap (the same principle as B1) | 1 FP in A: INV-TOT-001 compared the invoice total with the line items of the pages that were read, while page 1 had failed | validation `val-rules-v2` |
| B6 (remainder) | The attempt number is recorded on every model call, including whole-document and checker calls. First-attempt metrics for A−P and C come from the database. The metrics add `invalid_truncated` and `truncated_calls` | In dev pass 2, A−P and C calls had no attempt number, so their first-attempt metrics showed 0 and had to be recovered from the cache | — |
| Ablation consistency (evaluation tooling, ADR 0036) | A page with no usable answer is a failed page in A−R and A−P exactly as in A (page-extraction-failure exception; absent fields Not comparable, never Missing value). A−R: a page whose first attempt gave no usable answer. A−P: every page of a document whose whole-document request gave no usable answer | Each ablation must differ from A only in its named factor (bounded retry; page-scoped prompts). Before this fix, an unusable page had no values in A−R and A−P, so a required field there could be predicted as Missing value, which A never does (B1) | — |
| Request timeout (ADR 0036) | 120 s for every evaluation request (pinned in code, `EVAL_TIMEOUT_SECONDS`); app default and `.env.example` 120 s | Answers may now be up to 8,192 output tokens, and 60 s could cut off complete answers still being generated. A timeout pauses the job (B2) and is never a failed attempt | — |
| Runner (before dev pass 2) | The cap check counts only the arms selected for the run (`selected_totals`) | With arm G dropped and a Gemma cap of 0, the remaining estimate for G would have stopped a run that never calls Gemma | — (commit c9795a7) |
| Runner (before dev pass 2) | Daily-quota and per-minute rate-limit pauses are waited out until their resume time, and the arm then continues. Circuit-breaker pauses keep the 6-in-a-row stop rule | The approval for dev pass 2 said "if the daily quota runs out, pause and resume after the reset"; before this change the arm stopped instead | — (commit c9795a7) |
| Bundle listing (evaluation tooling, before dev pass 3) | Every split listing in `eval/` (oracle, report, runner, simulate) goes through `guard.bundle_folders`, which skips hidden entries (names starting with ".", such as macOS `.DS_Store`); test in `backend/tests/test_eval_guard.py` | A Finder `.DS_Store` file in a split directory would have been read as a bundle and crashed truth loading. The bundle set, ground truth and every score are unchanged: no bundle name starts with "." | — |
| A−P output limit (freeze, 2026-11-19) | Whole-document (A−P) requests ask for at most 16,384 output tokens (`EVAL_MAX_OUTPUT_TOKENS_WHOLE_DOCUMENT`); A, A−R and C keep 8,192. 16,384 is within the model's listed `outputTokenLimit` of 65,536 (models.list, 2026-11-16) | Dev pass 3's largest A−P answer used 7,135 of 8,192 tokens (87%), and a held-out document can be longer. A truncated answer is never accepted (a1), so too small a limit would lose whole documents in A−P only. **A−P's dev results (passes 1–3) were produced at 8,192 (2,048 in passes 1–2); held-out A−P uses 16,384.** A is unchanged. The limit is part of the cache key, so no dev A−P response is reused | — |
| Pinned settings (freeze, 2026-11-19) | Every setting that can change a prediction is pinned in `eval/arms.py` (`EVAL_FROZEN_SETTINGS`), not read from `.env`: temperature, thinking level, attempt and call budgets, page-image route, render DPI, text-layer threshold and the three tolerances. All equal the app defaults and the values recorded in the dev pass 3 run record | An environment override must not change a held-out result. Render DPI, the text-layer threshold and the per-document hard cap were not recorded in the dev run records; they are pinned at the app defaults | — |
| Frozen model check (freeze, 2026-11-19) | A live run refuses to start if the configured primary model ID, verified version or listed version differs from §15 (`check_frozen_model`) | §16: do not run with another model version | — |
| Scorer split option (evaluation tooling, freeze) | `eval/report.py` takes `--split heldout` with the held-out unlock; dev stays the default. No scoring logic changed | The scorer read the dev split only, so scoring held-out would otherwise have required changing a frozen file after the freeze | — |

**Model errors left unfixed (dev-iteration rule).** These are classified (b), model errors, and are not fixed: a prompt change made to remove them would be made to improve arm A's score, which the dev-iteration rule forbids.
- **b1:** three delivery-instruction destinations were returned without the country ("Port Antwerp" where "Port Antwerp, Belgium" is printed), giving 9 FP in A.
  - **Prompt v2 association.** Under extract-v1 (dev pass 1), the same three documents returned the full printed text. Under extract-v2, which says that "destination" is the port of discharge, "each as printed", the model returned only the port.
  - **Why it stays.** Both prompt versions require the value exactly as printed, so it is a model error; the v2 wording stays as frozen.
- **b2:** one destination was taken from an address line, giving 3 FP in A. The same error occurred in dev pass 1.

**Dev pass 3** re-runs A, A−P and C in full, because the cache key changed. A−V and A−R are computed from A's new results and cache. B is offline and unchanged. Dev pass 3 is the last dev pass unless it reveals a new pipeline defect.

**Dev pass 3 outcome (2026-11-19; `docs/evaluation/dev-pass-3.md`; dev only, not an evaluation result).** All arms except the dropped G completed on dev, using 214 primary requests and 282,639 input tokens, with no pause. No new pipeline defect was found. The remaining errors are model extraction errors (b1, b2 and the new b3, plus b4 in A−P) and are not fixed under the dev-iteration rule. **By the rule, there is no dev pass 4.** No prompt, schema, tolerance, rule, baseline or ground-truth change was made after the pass. The next step is freezing (Phase 4c), after approval.

## 15. Frozen specification (2026-11-19, `prereg-freeze-v1`)

Everything in this section is frozen. A change after the freeze is a deviation (§12).

**Hypothesis, metric and decision rule.**
- **H1:** on the 30 held-out bundles, the discrepancy-detection F1 of the full workflow (A) is higher than that of the deterministic baseline (B) (§1).
- **Primary metric:** micro-averaged discrepancy-detection F1, with TP, FP and FN pooled over the held-out bundles (§2).
- **Matching rule:** the key `(bundle_id, discrepancy_type, canonical_field, document_set)` with set semantics and no partial credit. Predictions are mapped through the rule-to-key table in §3, implemented in `eval/keys.py`.
- **Decision rule:** A beats B only if the 95% paired-bootstrap interval for F1(A) − F1(B), resampled by bundle, lies entirely above 0. Otherwise the result is "no demonstrated improvement" (§2).

**Arms.**

| Arm | Role | Status |
|---|---|---|
| A, full workflow | primary | run |
| B, deterministic baseline | primary comparison | run (offline) |
| A−V, no deterministic validation | secondary ablation, descriptive | run (from A) |
| A−R, no bounded retry | secondary ablation, descriptive | run (from A's first attempts) |
| A−P, whole-document prompts | secondary ablation, descriptive | run |
| C, LLM as checker | secondary arm, descriptive | run |
| G, second model (Gemma 4 31B) | secondary arm | **dropped** under the pre-registered stopping rule, with the evidence in §5 "Outcome". Not run on held-out; reported as dropped |

**Model (primary only; the evaluation never falls back).**
- **Stable ID:** `gemini-3.5-flash-lite`. **Verified version** (API `modelVersion`): `gemini-3.5-flash-lite`. **models.list version:** `3.5-flash-lite-07-2026`.
- **Checked at run start** (`check_frozen_model`, `model_versions.check_for_evaluation`). The runner refuses to mix model versions within a run.
- **Limits:** the listed `outputTokenLimit` is 65,536 (models.list, 2026-11-16). The free-tier limits are 15 RPM, 250,000 input TPM and 500 RPD (configuration, AI Studio, 2026-11-13).

**Versions.**

| Item | Frozen version |
|---|---|
| Pipeline | `p4b:extract-v2:schema-v2` |
| Extraction schema | `schema-v2` (`backend/src/cargomind/pipeline/schemas.py`) |
| Page prompts (A, A−R) | `extract-v2` (text), `extract-image-v2` (page image) |
| Classification prompts (used only when the rule classifier is inconclusive) | `classify-v1`, `classify-image-v1` |
| Classification rules | `cls-rules-v1` |
| Whole-document prompts (A−P) | `extract-whole-v2`, `extract-whole-image-v2` |
| Checker (C) | prompt `checker-v2`, schema `checker-schema-v1` |
| Validation rules | `val-rules-v2` (INV-LINE-001, INV-TOT-001, DOC-WGT-001, CNTR-FMT-001) |
| Reconciliation rules | `rec-rules-v2` |
| Baseline | `baseline-v2` (`eval/baseline.py`, 92 patterns; effort in `docs/evaluation/baseline-effort.md`) |
| Ground truth | truth-v2, generator `gen-v2` |

**Generation and request settings per arm** (pinned in `eval/arms.py`, never read from `.env`):

| Arm | Requests | Max output tokens | Temperature | Thinking | Timeout | Attempts |
|---|---|---|---|---|---|---|
| A | one per page (page image for pages without a text layer) | 8,192 | 0 | MINIMAL | 120 s | 3 per page; a truncated answer is never accepted or retried (a1) |
| A−V | none (A's extraction) | — | — | — | — | — |
| A−R | none (A's first attempts, same cache key) | — | — | — | — | first attempt only |
| A−P | one per document | **16,384** | 0 | MINIMAL | 120 s | 3 per document |
| C | one per bundle | 8,192 | 0 | MINIMAL | 120 s | 1 + at most 2 retries on schema failure |
| B | none | — | — | — | — | — |

The pinned pipeline settings are:
- **Budgets:** 1 classification call per document; hard cap 40 calls per document.
- **Page images:** render DPI 150.
- **Text layer:** a page counts as having one at 20 characters or more.

**Tolerances (pinned):**
- **Line arithmetic:** 0.01.
- **Invoice total:** 0.01 per line.
- **Weight reconciliation:** 0.5% relative.

**Maps** (frozen in code; summarised in §3 and ADR 0011, ADR 0012):
- **Reconciliation field map and required-fields map:** `FIELD_MAP` and `REQUIRED_FIELDS` in `backend/src/cargomind/pipeline/reconciliation.py`.
- **Party read paths** (name only): `READ_PATHS` in the same file.
- **Rule-to-key table:** `RULE_TO_KEY` in `eval/keys.py`.
- **Severity table:** `backend/src/cargomind/pipeline/exceptions.py`. It does not affect F1.

**Dataset.**
- **Manifest:** `eval/datasets/manifest.json`, overall SHA-256 `ad7db9d0ec924702b94f2c752efab0537830c02e612da621974907d03a782c88`.
- **Generator:** `gen-v2` at commit `a727796`, seed `20261117`.
- **Splits:** dev 20 bundles with families F1–F2; held-out 30 bundles with F3–F5, 86 keys.

**Statistics:**
- **Paired bundle bootstrap:** 10,000 resamples, seed `20261117`, 95% percentile interval.
- **Wilson intervals** for proportions.
- **Expected CI width:** §9.

**Pre-freeze changes and deviations:**
- **Dev history:** every change made before the freeze is listed in §13 and §14, and the dev passes are summarised in §17. The truth-v2 change is in §3 and §13.
- **Deviations at the freeze:** none (§12). The dropping of G applies a pre-planned rule and is not a deviation.

## 16. Held-out run protocol (Phase 7)

1. **Approval first.** The run starts only after explicit approval of the caps, model and time below.
2. **One run of all live arms**, in the order B, A, A−V, A−R, A−P, C, under one run ID. G is not run.
3. **Crashes.** After a crash or interruption, the run is resumed from the same run directory and response cache. That is a resume, not a re-run: finished bundles are kept, and cached answers are reused under the same keys. Quota and rate-limit pauses are waited out. More than 6 circuit-breaker pauses in a row stop the arm, which is then reported as incomplete.
4. **Version check at start.**
   - The configured primary model must equal §15.
   - The models.list version must equal `3.5-flash-lite-07-2026`.
   - **If the listed version differs, or is missing, the run does not start.** Stop and ask. Whatever is decided is logged in §12 as a deviation before any request is sent.
   - A change of the API-returned version during the run pauses the run (`model_version_changed`), and the same rule applies.
5. **Caps for the whole run:**
   - **Primary:** at most 420 requests and 1,200,000 input tokens. These sit above the estimate's upper bounds below, and the request cap stays below the 500 RPD quota.
   - **Gemma:** 0. **Fallback:** 0.
   - Failed requests count toward the caps.
   - Reaching a cap stops the arms that need the model. Raising a cap afterwards is a deviation, logged in §12.
6. **Held-out outputs are never inspected before scoring.**
   - During the run, only the runner's progress lines are read. They show per-bundle counts and usage, computed by the frozen arm code.
   - No extracted value, excerpt, model answer, database row, cache entry or held-out document is opened before the scored summary exists.
   - Held-out template code and `eval/datasets/heldout/` are not read at any point (§11).
7. **Scoring runs once, with the frozen scorer:**
   ```
   PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.report --run-id <id> --split heldout --heldout-manifest-sha256 <manifest hash> --out <file>
   ```
   Its output is committed as the result. The scorer is deterministic: a repeated invocation must produce the same figures (apart from `generated_at`), and any difference is logged.
8. **Post-run bug fixes.** A bug found after the run is fixed with a test, logged in §12 with its impact, and both results are reported. The original, as scored by the frozen code, is the pre-registered result; the corrected one is reported next to it and labelled.
9. **Run entry point.**
   - The existing live runner serves the dev split only (`--live-dev`). A held-out mode is added to the run harness (`eval/runner.py`, `eval/live.py`) before the run, with tests.
   - Those two files are not frozen (pacing, caps, resume, progress). The held-out mode must call the frozen arm functions in `eval/arms.py` unchanged, with the held-out unlock.
   - Adding it is recorded in §12 as a harness addition. It changes no frozen file.

**Held-out estimate (`python -m eval.runner --estimate`, 2026-11-19; an estimate, not a result; no model was called):**

| Arm | Model | Requests (upper, with retries) | Input tokens, conservative (upper) | Projected input tokens at the dev pass 3 ratio |
|---|---|---|---|---|
| A | `gemini-3.5-flash-lite` | 141 (156) | 140,681 (155,648) | ≈ 94,500 (× 0.67) |
| A−P | `gemini-3.5-flash-lite` | 128 (141) | 138,075 (152,099) | ≈ 92,700 (× 0.67) |
| C | `gemini-3.5-flash-lite` | 30 (90) | 284,130 (852,390) | ≈ 227,300 (× 0.80) |
| **Primary total** | | **299 (387)** | **562,886 (1,160,137)** | **≈ 414,500** |
| B, A−V, A−R | none | 0 | — | — |
| G | Gemma | not run (dropped) | — | — |

- **Daily limit:** 299–387 requests fit in one day of the primary's 500 RPD, as long as nothing else uses the primary's quota that Pacific day.
- **Time:**
  - **Floor:** at least about 20 minutes, from the RPM and TPM limits.
  - **Expected:** about 25–33 minutes without pauses, at dev pass 3's pace (214 requests in about 18 minutes, about 5 s per request).
  - **With a quota pause:** the run waits until midnight Pacific time and continues.
- **Request margin:** dev pass 3 sent 214 requests against an estimate of 213, and used 0.73 × the conservative token estimate. That ratio is a projection, not a guarantee.

## 17. Dev history (dev split only; none of these is an evaluation result)

| Pass | Date | Pipeline state | Primary requests / input tokens | A F1 | B F1 | A − B (95% CI) | Outcome |
|---|---|---|---|---|---|---|---|
| 1 | session 1 before 2026-11-18; session 2 2026-11-18 | prompts v1, schema v1, truth-v1 | see `dev-pass-1.md` (two sessions; cap 450 / 400,000) | 0.188 (truth-v1); 0.167 re-scored on truth-v2 | 0.889 (truth-v1); 0.836 re-scored on truth-v2 | — | defects B1–B8 found and fixed (§13); G dropped (§5) |
| 2 | 2026-11-18 | B1–B8 fixed: v2 prompts, schema-v2, baseline-v2, truth-v2 | 269 / 301,864 | 0.857 | 0.894 | −0.036 (−0.156 to +0.077) | defects a1, a2 and the B6 remainder found and fixed (§14) |
| 3 | 2026-11-19 | a1, a2 and the B6 remainder fixed | 214 / 282,639 | 0.902 | 0.894 | +0.009 (−0.094 to +0.114) | no new pipeline defect; no dev pass 4 (dev-iteration rule) |

- **Reports:** `docs/evaluation/dev-pass-1.md`, `dev-pass-2.md` and `dev-pass-3.md`, with JSON summaries next to each.
- **Model errors left unfixed:**
  - b1: a destination returned without its country.
  - b2: an address line taken as the destination.
  - b3: a total returned on a page that does not print it.
  - b4: a correct value cited on the wrong page, in A−P.
- **Not fixed under the dev-iteration rule:** two candidate changes for b3 (a prompt change, or setting aside unverified values) were reported and not proposed. Neither was made.

<!-- FREEZE: the SHA-256 of this document is computed over the bytes before this line. -->
## 18. Frozen files and their SHA-256 (prereg-freeze-v1; amended v1.1)

The pre-registration's own hash covers its bytes up to, but not including, the `FREEZE` marker line above. That keeps the hash table out of the hash. `backend/tests/test_prereg_freeze.py` recomputes every hash in `make check`. Any change to a frozen file therefore fails the check until this table is updated, and updating it requires a §12 deviation entry (CLAUDE.md).

**Hash history:**
- **Pre-registration at `prereg-freeze-v1`:** `ab6b9eabaf458f44b19f7c1c5e4e6d7640418c8550d6ed9b4e1791d1424b0531`.
- **At `prereg-freeze-v1.1`:** the row below, after deviation 1 (§12).
- **Other frozen files:** none has changed since v1.

| File | Role | SHA-256 |
|---|---|---|
| `docs/evaluation/preregistration.md` | pre-registration (bytes before the FREEZE marker; v1.1) | `21d152de2c0c3647f88e4abfe44bd42697e9d20032e22d58dea9f7be3e538f66` |
| `eval/datasets/manifest.json` | dataset manifest (hashes every bundle file and its ground truth) | `35109b6abd7e948d0a4210c6008f27cb195b176daf21f0c5822d607a9f11b89c` |
| `backend/src/cargomind/pipeline/prompts/extraction_v2.py` | prompt: page text extraction | `6138681a6598f81aaa52fb8828559f6780182c0e43bd0b74a32c9fa6b8aa5241` |
| `backend/src/cargomind/pipeline/prompts/extraction_image_v2.py` | prompt: page image extraction | `fd53527a69602f34e68b5cf053f5c07591946e4b85ebed2f27c448918c962b92` |
| `backend/src/cargomind/pipeline/prompts/classification_v1.py` | prompt: classification (text) | `2bf26e53f8894a612f41e384a55ed3d13fcfd38927eaa53d0a0bfdf3fdf5edc5` |
| `backend/src/cargomind/pipeline/prompts/classification_image_v1.py` | prompt: classification (image) | `6c868ea723b464086dab84b7d831cc5374ce24e65900a8e0991e6ed83e688b75` |
| `backend/src/cargomind/pipeline/prompts/data_block.py` | prompt: document-text data block (injection defence) | `847a5243aa2c0f5a4b5a2e36c6d25915722b935bc775ad4df8437f052b9c33d2` |
| `eval/prompts.py` | prompts: whole-document (A−P) and checker (C), checker schema | `9ef7c0f24602e914398f4604bae6002a4dd45f58d854c9b79b10cf83efe2bfa5` |
| `backend/src/cargomind/pipeline/schemas.py` | extraction schemas | `eb3a8beb8a64d99a365775dd80873a9826f1d4fc22de3bd7f6f554fbfcc20e5e` |
| `backend/src/cargomind/pipeline/output.py` | output parsing and repair allowlist | `15a8e344ebd74e0d1599614b9a9c2e27196422fc511d7c74797adafdb9a70bda` |
| `backend/src/cargomind/adapters/model/schema_compat.py` | schema conversion for the provider | `35160ed4a9e3b65f206461f54dbcdbe9afb58ee53697001aa1652e0d86186ed2` |
| `backend/src/cargomind/pipeline/types.py` | pipeline types | `9740ca7e9f310bd86d58788e1674f6a5ada785f355021418e7c2419b466d4fde` |
| `backend/src/cargomind/pipeline/normalization.py` | normalization | `3c118a6ffac2b80f429cbf674c646c1b6c312945853f967626e2e17c2ebaa00d` |
| `backend/src/cargomind/pipeline/validation.py` | validation rules and tolerances | `fdf5daec8c9ef64f789b7d8c66e929af5d5e3f41d18cf6c3748a4cf59161be0d` |
| `backend/src/cargomind/pipeline/reconciliation.py` | reconciliation; field map; required-fields map | `c58bff0ec227113300511d604d04dd061b2eb644ab792ea85ba1e3d84287c0d2` |
| `backend/src/cargomind/pipeline/classification.py` | rule classifier | `62318ca3d6d94c546b43c8412656db0c901c93410c20b48bf6e4b51e34c25727` |
| `backend/src/cargomind/pipeline/containers.py` | container-number check (ISO 6346) | `8131d83ffdcf2fc842ab67a3f4302d8ff0eceab93c368589fc4c0e79e86e1cb1` |
| `backend/src/cargomind/pipeline/exceptions.py` | exception generation and severity table | `e6f5603f83c1cc5e6ffdc7e32b8d3270c94d5be3c3e1a31666eda114a08d3e98` |
| `backend/src/cargomind/pipeline/provenance.py` | provenance | `6528cabd18f7ee5d0c878463607ae6b17b7b7e889f97da7980147377fd7b1552` |
| `backend/src/cargomind/pipeline/budget.py` | call budgets | `19186f95a341a797d50497915a4b7556a2c1cc28fa59f563cece174e365f7ff4` |
| `backend/src/cargomind/pipeline/view.py` | document views for rules | `91e67ae005cb91c05d5c293a7a281a14560e5604c28f9947ccfad86a9c7538d2` |
| `backend/src/cargomind/services/evidence_match.py` | excerpt verification | `8d05d976151cc79ab132225c157532563a892ea41119f2a8c384731c1f4f4374` |
| `backend/src/cargomind/services/results.py` | saving extracted values | `54defa398750a9ad50be25bc1456a928ffc1c9569bca8434c4538c92718b59b7` |
| `backend/src/cargomind/services/processing.py` | page-scoped extraction workflow | `479bde0814938928444827c95a4e4cb9ae2fc58be63dd470141910c93e62c8e8` |
| `backend/src/cargomind/services/model_gateway.py` | gateway: cache key, retries, truncation | `4320758cd8a88738f2f94ad9661f1b95744fd666fa6269d658bc13f882e515b6` |
| `backend/src/cargomind/services/versions.py` | pipeline version | `3effb4b448297b446f45ef0325b4f03bdcd2c43771163ab9d84fee4fb17c45c7` |
| `backend/src/cargomind/adapters/model/base.py` | model request and result types | `92e10cd96b2269cdc7584dc9c1221633d26401840afbc784a76f266af2850a3a` |
| `backend/src/cargomind/adapters/model/gemini.py` | Gemini request shape | `3beecf0bd1e212134f2e29377a30e2adb11cd98534df9fa0ae9000ce803bf16c` |
| `backend/src/cargomind/adapters/text/pdf_text.py` | text-layer extraction | `eeab73d27c261ec9d337e42c74f758c565b6da022ecd246b7574823bd642f6b9` |
| `backend/src/cargomind/adapters/text/render.py` | page rendering | `6ccfbc157079d0dcdf1e72dbd8477339d2f30f0c70e7fcf673b633ded0226c01` |
| `backend/src/cargomind/adapters/text/tesseract.py` | Tesseract OCR | `d68237e1ca6a8035ee1c674e2450c23db35b18a9bfcf5dabf98bcacc5da0a3ea` |
| `eval/baseline.py` | baseline rules (arm B) | `c4b0e9519ab4c38628c40f16c235456b66a37c11e90d126463ea1bb1b979a69d` |
| `eval/pagetext.py` | shared page text (B and A text routes) | `14bf603954ac6eedcc013dbbe527dc7e4b434b010e710ba961e20077fb53d37d` |
| `eval/arms.py` | arm definitions; pinned settings; frozen model | `821539b5eaae0334ce318866e90ac9737a735c9183aaf1e572a9a084ec63029c` |
| `eval/workspace.py` | scoring workspace | `5ee3e46eff6883eb1a516a390060f70fdd02b9f88f256b0c77782487858698ef` |
| `eval/keys.py` | scorer: rule-to-key table, predicted keys | `55af9f6b43dbf019864d7fe6d2164ef7f2aaa0830e7258b4d5a72341cc2249d6` |
| `eval/oracle.py` | scorer: ground-truth keys, comparison | `769bd45e84ee9cf6eee6d22085feea811f5878ca83524e80de4c0b71158c9dcd` |
| `eval/metrics.py` | scorer: metrics | `32cc9191d9c538bb35f2eb0b7cea041fb2b2c87d9792008759a9708d0f665e4d` |
| `eval/stats.py` | scorer: F1, Wilson, paired bootstrap (seed, resamples) | `161d56d40284ab88197526723028cd17fdba4be6f70d120e869e2f829c5c1239` |
| `eval/report.py` | scorer: summary | `51198bf67d786ac70b24e8f6d11e9e9167167c23b0ff9d028f08aa85d5e2e620` |
| `eval/guard.py` | held-out lock and bundle listing | `583adade2d1552d5c4c6fb3bb7c610bf2ddd7016c0c6051e8ec12f2045fc3fb7` |
