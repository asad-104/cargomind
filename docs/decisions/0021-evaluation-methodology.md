# ADR 0021 — Evaluation methodology and pre-registration

**Status:** Accepted

## Context
Claims about the workflow must be backed by a pre-registered evaluation on synthetic data with exact ground truth, and the held-out set must be run once.

## Decision
- 50 seeded synthetic bundles: 20 dev and 30 held-out. Held-out bundles use layout templates not seen in dev. A manifest records the SHA-256 of every file, the generator commit and the seed.
- **Primary metric:** discrepancy-detection F1 on held-out, full workflow (A) vs deterministic baseline (B). Decision rule: A beats B only if the 95% paired-bootstrap CI (resampled by bundle) on F1(A) − F1(B) lies entirely above 0.
- **Ablations:** A−V, A−R, A−P. **Secondary arm:** LLM-as-checker (C).
- Model outputs are cached by (document, page, model, prompt version). The runner is resumable and throttled, and prints a call/token/time estimate, then waits for approval.
- The pre-registration (`docs/evaluation/preregistration.md`) is committed before any held-out run. Deviations are logged with date and reason.
- The expected CI width is computed by simulation on the generator in Phase 4 before freezing.

## Alternatives considered
- **Public real-world datasets:** no exact ground truth for planted discrepancies.
- **Single train/test without held-out templates:** risks overfitting prompts to layouts.
- **p-values on many metrics:** multiple-comparison problems; only the primary has a decision rule.

## Consequences
- Results are limited to synthetic data and must be reported as such.
- With 30 held-out bundles the CI may be wide; this is stated up front.
