# CargoMind Evaluation — Pre-registration

> **DRAFT. Not frozen.** This document will be frozen in Phase 4: committed and tagged before any held-out run. No results exist yet. Every number below is either a design choice or a labelled estimate.

## 1. Question and hypothesis

**Question:** Does the full CargoMind workflow (AI extraction inside a deterministic validation and reconciliation pipeline) detect planted shipment-document discrepancies better than a deterministic, model-free baseline that uses the same text input?

**H1:** On the held-out set, discrepancy-detection F1 of the full workflow (A) is higher than that of the deterministic baseline (B).

## 2. Primary metric and decision rule

- **Primary metric:** micro-averaged discrepancy-detection F1 on the 30 held-out bundles: TP, FP and FN are pooled over all bundles, and F1 = 2TP / (2TP + FP + FN).
- **Decision rule:** A beats B **only if** the 95% paired-bootstrap confidence interval for F1(A) − F1(B), resampled by bundle, lies **entirely above 0**. Otherwise we report "no demonstrated improvement", whatever the point estimate. There is no one-sided test, interim look or alternative primary metric.

## 3. Matching rule for F1

1. **Ground-truth discrepancy key:** `(bundle_id, discrepancy_type, canonical_field, document_set)`, where `document_set` is the unordered set of document IDs involved (one ID for single-document rules such as line arithmetic, two for cross-document pairs). For a fact reported in three or more documents, the ground truth lists:
   - for Mismatch, every document pair whose values differ beyond the frozen tolerance
   - for Missing value, every pair in which exactly one value is missing

   Pairs that agree within tolerance, or in which both values are missing, are not ground-truth discrepancies.
2. **Predictions per arm:**
   - Arms A, B, A−V, A−R and A−P: every ShipmentException whose source is a failed ValidationResult, or a ReconciliationResult with status Mismatch or Missing value. Exceptions from Needs review or Not comparable are **not** predictions.
   - Arm C: the discrepancy list returned by the model.
   - Each prediction is mapped to a key with a fixed table that maps a source to `(discrepancy_type, canonical_field)`. The table is frozen with this document. Each discrepancy type has exactly one owner, so one discrepancy cannot produce two predictions from different stages:
     - **Within-document validation rule IDs** (ADR 0010): `INV-LINE-001`, `INV-TOT-001`, `DOC-WGT-001`, `CNTR-FMT-001`.
     - **Reconciliation fields** (ADR 0011), which own every cross-document check: gross/net weight, package count, total quantity, currency, container numbers, PO and other references, shipper/consignee, origin/destination.
3. Identical predicted keys within a bundle are collapsed before matching (set semantics).
4. **TP:** predicted key equals a ground-truth key. **FP:** predicted key not in the ground truth. **FN:** ground-truth key not predicted.
5. A prediction that has the right field but the wrong document set, or the right documents but the wrong type, counts as one FP plus one FN. There is no partial credit in the primary metric.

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

## 5. Arms

| Arm | Description | Model calls |
|---|---|---|
| **A** Full workflow | Page-scoped AI extraction with bounded retry, then normalization, deterministic validation and reconciliation | Yes |
| **B** Deterministic baseline | Same text input as A (text layer, or the same cached OCR text), then regex/keyword field extraction, then the identical normalization, validation and reconciliation | No extraction-model calls; shares A's cached OCR text if OCR is via Mistral |

## 6. Ablations (secondary, descriptive)

| Arm | Change from A | Extra calls |
|---|---|---|
| **A−V** No deterministic validation | Within-document validation rules (ADR 0010) disabled; reconciliation, which owns all cross-document checks, still runs. Computed from A's cached extraction | None |
| **A−R** No bounded retry | Only first attempts used; pages invalid on the first attempt count as `extraction_failed`. Computed from A's cached first attempts | None |
| **A−P** Whole-document prompts | One extraction prompt per document instead of per page | Yes |

## 7. Secondary arm: LLM as checker (C)

- **Input:** A's cached, normalized extracted fields for the whole bundle (JSON, no raw document text), plus the discrepancy taxonomy.
- **Task:** the model returns a schema-constrained list of discrepancies `(type, canonical_field, document_ids, explanation)`.
- **No deterministic rules or reconciliation run in C.** This tests the "validation is code, never the LLM" design directly.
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
- **Expected CI width (rough estimate, not a result):** with 30 held-out bundles and about 3–4 planted discrepancies per non-clean bundle (≈ 70–110 ground-truth keys), the 95% CI half-width for a single arm's F1 might be roughly ±0.05 to ±0.12. This guess **will be replaced by a simulation on the generator in Phase 4, before freezing**: synthetic predictions at several assumed error rates, run through the same bootstrap.
- Only the primary comparison has a decision rule. All other results are reported as estimates with intervals, without significance claims.

## 10. Caching, reproducibility and run protocol

- **Cache key:** SHA-256 of document bytes, page (or `whole` for A−P), provider, model, model version, prompt version, schema version and attempt index. Temperature is `MODEL_TEMPERATURE` (0). Cache entries are never edited by hand.
- **Runner:** resumable and throttled (ADR 0006). Before any run it prints the estimated calls, tokens and time, then waits for approval.
- **Rough planning estimate (not measured):** ≈ 50 bundles × ≈ 5 documents × ≈ 1.5 pages ≈ 375 pages. A ≈ 375–600 calls including retries; A−P ≈ 250 calls; C ≈ 50–150 calls; dev and held-out together ≈ 700–1,000 calls, ≈ 2–5 M tokens and ≈ 1–3 h at 1 req/s. To be replaced by the runner's own estimate.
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
- **Held-out run:** one run of all arms. A crash mid-run is resumed from cache and is not a re-run. Any post-run bug fix is logged as a deviation, and both the original and corrected results are reported.

## 11. Threats to validity (to report with results)

- Synthetic data, and the same author wrote the generator and the prompts. Mitigated by unseen held-out templates and no inspection of held-out data.
- Model version drift; mitigated by the pinned dated version and the cache.
- Baseline strength depends on regex effort. The baseline is frozen before held-out, and the effort spent on it is documented.
- A small held-out set gives wide intervals.
- Uncertain values are routed to Needs review instead of Mismatch (ADR 0011), and Needs review exceptions are not predictions. This trades recall for safety: a real discrepancy involving an uncertain value counts as a false negative. It is reported together with the review rate.

## 12. Deviation log

| Date | Section | Deviation | Reason | Impact |
|---|---|---|---|---|
| — | — | (none yet) | — | — |
