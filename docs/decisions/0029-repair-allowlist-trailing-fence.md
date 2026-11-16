# ADR 0029 — Repair allowlist: strip a single unpaired trailing code fence

**Status:** Accepted (2026-11-16)
**Supersedes in part:** ADR 0008, "Malformed output" item 3 (the repair allowlist). The rest of ADR 0008 is unchanged.

## Context
In the 2026-11-16 feasibility test, Gemma 4 31B answered the page-image request with complete, schema-conforming JSON followed by one stray ```` ``` ````, with no opening fence. The existing allowlist only removes a *paired* fence, so the answer was rejected as invalid JSON. Its values were all correct when read without the fence.

## Decision
1. **Add `strip_trailing_code_fence` to the allowlist, for all models.** It applies only when all of the following hold:
   - the raw text is not valid JSON;
   - it contains exactly one ```` ``` ````;
   - that fence is at the very end (trailing whitespace allowed);
   - the text does not start with a fence.

   The full allowlist is now: `strip_code_fence`, `strip_trailing_code_fence`, `strip_bom` and `remove_trailing_commas`. Each touches only characters outside JSON strings, so none can change a value. If what is left is still not valid, the output is rejected as before.
2. **Repairs are recorded on the field.** `extracted_fields.output_repairs` lists them, and the existing `extraction_repaired` audit event stays.
3. **Each extraction model call records its output status:** `model_calls.attempt` (1 = first) and `model_calls.output_status`, which is one of:
   - `valid`: schema-valid as returned;
   - `valid_after_repair`: schema-valid after an allowlisted repair;
   - `invalid`.
4. **"Valid on first attempt" and "valid after allowed repair" are reported separately, never merged:**
   - `/usage` → `models_today[]` shows `first_attempt_valid_today`, `first_attempt_valid_after_repair_today`, `first_attempt_invalid_today` and `retry_calls_today`;
   - the feasibility report shows them separately;
   - so will the Phase 4 evaluation report.

## Consequences
- Gemma's image answer from the feasibility test now counts as *valid after allowed repair*: 27/27 correct, 23/27 excerpts verified. This was recomputed offline from the recorded response; no new call was made.
- A model that habitually adds fences is visible in the metrics instead of hidden.
