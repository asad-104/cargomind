# ADR 0034 — Fixes after dev pass 1 (reconciliation, budgets, parties, places, excerpts)

**Status:** Accepted (2026-11-18)

**Supersedes in part:**
- **ADR 0011:** the Missing value definition, and party and place comparison;
- **ADR 0014:** what counts against the page and document call budgets;
- **ADR 0009:** adds one excerpt match type.

All other decisions in those ADRs stand.

## Context
Dev pass 1 (`docs/evaluation/dev-pass-1.md`; not an evaluation result) found that arm A's dev F1 (0.188) was dominated by pipeline defects, not by extraction errors:
- **B1 and B2:** 309 of 413 false positives and 19 of 20 misses came from documents whose extraction had failed after provider 5xx errors. Those documents were then read as having "no value" for every field.
- **B3:** 88 false positives compared a party name with a name-plus-address block.
- **B4:** 16 came from place formatting.

The fixes below are general rules. None is keyed to a dev bundle, and each has a test that failed before the fix.

## Decision
1. **B1, Missing value and failed pages (supersedes ADR 0011's "present in one, absent in the other").**
   - **Failed pages.** A field absent from a document with a page whose extraction failed (a page-extraction-failure exception and no field rows) is **Not comparable**. The value may be on the failed page, and the existing page-failure exception owns the problem. Not comparable is not a prediction and raises no exception.
   - **Required fields only.** **Missing value** is reported only when the other document's pages were all read and the field is required for its document type (the frozen `REQUIRED_FIELDS` map). The absence of a field that is not required is not a discrepancy, so no result is produced. Every Missing value is therefore Medium severity (ADR 0012's "required" row).
   - **Ground truth (truth-v2)** uses the same definition. It was re-derived openly, because the oracle failed under B1 (7 dev keys), and the scorer is unchanged. Details are in the pre-registration, "Changes since dev pass 1".
2. **B2, provider failures pause and never fail (supersedes ADR 0014's budget counting).**
   - **Pause, not failure.** A request that returns no output because of HTTP 5xx or a timeout is retried with backoff by the gateway, and then the job **pauses** with `model_unavailable`. It resumes when the circuit breaker clears, or after `MODEL_UNAVAILABLE_RETRY_SECONDS` (default 60) if the breaker is closed.
   - **Budgets.** Such requests do not count against the page attempt budget or the per-document call budget. Page attempts are counted from stored calls that returned output, so a pause and resume never reset them.
   - **Scope.** This applies to the app and the evaluation runner alike (same gateway and handler). It enforces CLAUDE.md: "If the model API fails, the job pauses."
3. **B3, parties: name and address (schema-v2).**
   - **Schema.** `shipper` and `consignee` become objects with `name` and `address`, each a value with its own excerpt.
   - **Reconciliation** reads `<party>.name` only, normalized for case, whitespace and punctuation (Unicode punctuation removed). There is no legal-suffix rewriting ("Ltd" ≠ "Limited").
   - **Address.** It is extracted and shown, but not reconciled in v1.
   - **Baseline.** The baseline makes the same split (baseline-v2), for fairness.
4. **B4, places: port and country.**
   - **Normalization.** From a multi-line block, the first line with a comma ("City, Country") is used, and text after a "Port" or "Port of" word is kept, so street parts before it are dropped. Then the party-name cleaning is applied. The raw value is always kept.
   - **Prompt v2** states that "destination" is the port of discharge, never a warehouse, dock or delivery address.
   - **Scope.** The normalization is shared by all arms.
5. **B5.** The Missing value explanation reads "<field> is on document X but not on document Y, where it is required".
6. **B8, excerpt match type `normalized_spacing` (adds to ADR 0009).**
   - **Rule.** After the existing normalization, the space between a digit and a letter is removed on both sides ("17,475.8 kg" matches OCR "17,475.8kg").
   - **Digit groups.** Spaces between two digits are kept, so digit groups are never joined.
   - **Recording.** The match type is stored as usual.
7. **Token estimator.**
   - **Calibration.** It was calibrated on dev pass 1: 223 text requests were rebuilt offline and compared with provider-reported input tokens. The ratio had median 1.18 and maximum 1.57 against chars/4 × 1.2.
   - **New margin.** The text margin becomes 2.0, which covers the maximum with about 6% to spare. The image tile rule is unchanged; it overestimates by about 40%.
   - **Use.** The estimate is used only for caps and TPM reservation; recorded usage always comes from the provider.

## Consequences
- **Version bumps:**
  - prompts `extract-v2`, `extract-image-v2`, `extract-whole-v2`, `extract-whole-image-v2` and `checker-v2`;
  - schema `schema-v2`, reconciliation rules `rec-rules-v2`, baseline `baseline-v2`;
  - pipeline version `p4b:extract-v2:schema-v2`;
  - generator `gen-v2`: documents identical, truth-v2.

  Dev pass 1's cached outputs keep their old versions and are not reused for arms A, A−P and C.
- **Freeze checklist.** The required-fields map now defines ground truth as well as severity. It is listed in the pre-registration freeze checklist.
