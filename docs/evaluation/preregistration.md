# CargoMind Evaluation — Pre-registration

> **DRAFT. Not frozen.** This document will be frozen in Phase 4: committed and tagged before any held-out run. No results exist yet. Every number below is either a design choice or a labelled estimate.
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
    | Dev | 20 | 92 | 101 | 5 | 63 (truth-v1: 70) |
    | Held-out | 30 | 128 | 141 | 10 | 86 (truth-v1: 93) |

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
| **A** Full workflow, primary model | Page-scoped AI extraction with bounded retry using the primary model (`gemini-3.5-flash-lite`, the version verified live and recorded at freeze), then normalization, deterministic validation and reconciliation. Pages without a text layer use the route frozen at freeze (route b, page image, is the app default per ADR 0027; route a, Tesseract text, is the alternative) | Yes (primary only; the evaluation never falls back) |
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
| **A−P** Whole-document prompts | One extraction prompt per document instead of per page: all page texts in one data block, or all page images for scanned documents (`extract-whole-v1`, `extract-whole-image-v1`). Each value is cited on the first page whose text contains its excerpt; line items are re-indexed per page | Yes |

## 7. Secondary arm: LLM as checker (C)

- **Input:** A's cached, normalized extracted fields for the whole bundle (JSON with page, field path, normalized value and uncertain flag; no raw document text), plus the discrepancy taxonomy. The tolerances and the reconciliation field map are stated in the prompt (`checker-v1`). The payload carries the bundle's synthetic reference ID, which encodes no discrepancy information.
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
- **Expected CI width (simulation, not a result; `docs/evaluation/ci-width-simulation.md`).** Predictions were simulated over the real held-out structure (30 bundles, 93 keys, 1,568 candidate checks; counts only) at assumed per-key miss rates (0.05–0.30) and per-check FP rates (0.002–0.02). Each simulated dataset went through the same paired bundle bootstrap: 200 simulations per setting, 2,000 resamples each, seed 4242.
  - **Single-arm F1:** expected 95% half-width about **±0.03 to ±0.08**; 90th percentile up to ±0.10.
  - **F1(A) − F1(B):** expected half-width about **±0.05 to ±0.09**, with the two arms' errors assumed independent (conservative).
  - A true gap of about 0.12 F1 had a CI entirely above 0 in 94% of simulations; a gap of about 0.03 in 22%.
- Only the primary comparison has a decision rule. All other results are reported as estimates with intervals, without significance claims.

## 10. Caching, reproducibility and run protocol

- **Cache key:** SHA-256 of document bytes, page (or `whole` for A−P), provider, model, model version, prompt version, schema version, attempt index and generation settings (temperature, maximum output tokens, thinking setting; added after dev pass 2, §14). Temperature is `MODEL_TEMPERATURE` (0); maximum output tokens 8,192 for every evaluation request, pinned in code. Cache entries are never edited by hand.
- **Runner:** resumable and throttled (ADR 0006). Before any run it prints the estimated calls, tokens and time, then waits for approval.
- **Planning estimate (from `python -m eval.runner --estimate`, 2026-11-17; an estimate, not a result).**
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
- **Freeze checklist** (all committed and tagged before held-out):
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
- **Held-out run:** one run of all arms. A crash mid-run is resumed from cache and is not a re-run. Any post-run bug fix is logged as a deviation, and both the original and corrected results are reported.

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
| — | — | (none yet) | — | — |

Arm G being dropped on 2026-11-18 is **not** a deviation: it applies the pre-planned stopping rule in §5, as that rule required. It is recorded in §5 "Outcome" so that it can be traced.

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

**Model errors left unfixed (dev-iteration rule).** These are classified (b), model errors, and are not fixed: a prompt change made to remove them would be made to improve arm A's score, which the dev-iteration rule forbids.
- **b1:** three delivery-instruction destinations were returned without the country ("Port Antwerp" where "Port Antwerp, Belgium" is printed), giving 9 FP in A.
  - **Prompt v2 association.** Under extract-v1 (dev pass 1), the same three documents returned the full printed text. Under extract-v2, which says that "destination" is the port of discharge, "each as printed", the model returned only the port.
  - **Why it stays.** Both prompt versions require the value exactly as printed, so it is a model error; the v2 wording stays as frozen.
- **b2:** one destination was taken from an address line, giving 3 FP in A. The same error occurred in dev pass 1.

**Dev pass 3** re-runs A, A−P and C in full, because the cache key changed. A−V and A−R are computed from A's new results and cache. B is offline and unchanged. Dev pass 3 is the last dev pass unless it reveals a new pipeline defect.

**Dev pass 3 outcome (2026-11-19; `docs/evaluation/dev-pass-3.md`; dev only, not an evaluation result).** All arms except the dropped G completed on dev, using 214 primary requests and 282,639 input tokens, with no pause. No new pipeline defect was found. The remaining errors are model extraction errors (b1, b2 and the new b3, plus b4 in A−P) and are not fixed under the dev-iteration rule. **By the rule, there is no dev pass 4.** No prompt, schema, tolerance, rule, baseline or ground-truth change was made after the pass. The next step is freezing (Phase 4c), after approval.
