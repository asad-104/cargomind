# ADR 0009 — Provenance and evidence-based confidence

**Status:** Accepted; superseded in part by ADR 0034 (2026-11-18): adds the `normalized_spacing` excerpt match type (B8)

## Context
CLAUDE.md forbids invented evidence or confidence. The chat API is not assumed to expose usable token probabilities, and model self-reported confidence is not calibrated.

## Decision
- **Provenance per field:** raw value, normalized value, document ID, page number, source excerpt, validation status, review status, provider, model, model version, prompt version, OCR provider/version where relevant.
- **Confidence** is a set of separately stored, evidence-based signals, not one number:
  1. `excerpt_verified`: the excerpt is found on the cited page verbatim, or after documented normalization (whitespace collapse, case-fold, Unicode NFKC). The match type is stored.
  2. `value_in_excerpt`: the raw value appears inside the excerpt.
  3. `schema_attempt`: valid on the first attempt, or after N retries.
  4. `rule_results`: the validation results that reference the field.
- A field is `uncertain` if `excerpt_verified` is false, `value_in_excerpt` is false, or the excerpt is missing.
- **Self-reported confidence** (if a schema includes it) is stored as `self_reported_confidence`, labelled "self-reported" in UI and export, never rendered as a calibrated percentage, and never used to auto-confirm.

## Alternatives considered
- **Logprob-based confidence:** availability unverified; would need calibration evidence.
- **Single blended score:** hides how it was derived and invites false precision.
- **Showing model self-reported scores as confidence:** misleading.

## Consequences
- The UI shows confidence as labelled badges (e.g. "Excerpt verified", "Retried 1×"), not percentages.
- Calibration claims require evaluation evidence, which is out of v1 scope.
