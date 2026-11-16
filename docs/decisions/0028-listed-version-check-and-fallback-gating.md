# ADR 0028 — Listed-version check at start, and fallback gating

**Status:** Accepted (2026-11-16)
**Supersedes in part:** ADR 0026 §4 (model ID rule: adds a second, listed-version check) and §6 (fallback: now gated).

## Context
The feasibility test on 2026-11-16 found that `modelVersion` in every `generateContent` response is the model ID itself (`gemini-3.5-flash-lite`, `gemma-4-31b-it`), not a dated version. The per-call check from ADR 0026 §4 therefore cannot detect a re-route behind a stable ID; Google's docs give an example of such a re-route. `GET /v1beta/models` does return a dated `version` per model: `3.5-flash-lite-07-2026` for the primary, `001` for Gemma.

## Decision
1. **Listed-version check.** At app start and at evaluation start, the backend reads `models.list` and compares each configured model's `version` with a stored value:
   - `GEMINI_PRIMARY_LISTED_VERSION`
   - `GEMINI_FALLBACK_LISTED_VERSION`
   - `GEMINI_SECOND_ARM_LISTED_VERSION`
2. **On a mismatch, or if the model is missing from the list:** the model is blocked. Jobs that need it pause with `model_version_changed` until a person updates the stored value and restarts the app.
3. **No stored value, or the list cannot be read:** the model is blocked with `model_version_unverified`. Nothing is sent to a model that has not passed the check.
4. **The per-call check from ADR 0026 §4 stays:** the returned `modelVersion` is compared with `*_VERIFIED_VERSION`.
5. **Gemini counts as configured only when complete.** It needs the API key, the primary model ID, the primary verified version and the primary listed version.
6. **The fallback is disabled until both its verified and listed versions are set.** Until then, a primary daily-quota exhaustion pauses the job until the Pacific-midnight reset instead of falling back.
7. **The evaluation runner** calls `model_versions.check_for_evaluation` with a fresh `models.list` before its first request, and refuses to start if any model in the run is blocked. The runner itself is built in Phase 4.

## Limitation
This only detects changes that Google exposes in `models.list`. A change behind the same listed `version` cannot be detected by this check. The per-call `modelVersion` echoes the model ID, so it cannot detect that kind of change either. Within a run, the evaluation runner's same-version rule depends on these same two signals.

## Consequences
- **One extra `models.list` request at each app start and evaluation start.** It costs no tokens.
- **A fresh install with an incomplete `.env` makes no model call.** Jobs pause and show the reason in the UI.
- **The fallback model (Gemini 3.1 Flash Lite) has not been verified live** (0 requests in the feasibility test). It stays disabled until a person sets both of its versions.
