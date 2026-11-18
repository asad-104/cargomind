# ADR 0026 — Switch AI provider from Mistral to the Gemini API free tier

**Status:** Accepted (2026-11-16). Partly superseded: §8 route default by ADR 0027; §4 and §6 by ADR 0028; the cache key by ADR 0035 (adds the generation settings).
**Supersedes:** ADR 0005 (model provider adapter and pinned Mistral model) and ADR 0007 (text extraction and OCR strategy). Both were still Proposed and are now marked Superseded.
**Amends, without editing them:** ADR 0006 (provider limits; per-model limits replace "~1 req/s") and ADR 0022 (the "Mistral key" in CI wording now refers to the Gemini key; no key is used in CI).

## Context
- A Mistral API key could not be created without upgrading to a paid plan. This project must cost nothing (CLAUDE.md rule 4), so Phase 3c (first live Mistral run) never started.
- The Google Gemini API has a free tier with per-model limits. The limits for this project's Google Cloud project, read from the AI Studio console on 2026-11-13 by the project owner:

  | Console name | RPM | TPM (input) | RPD | Role in CargoMind |
  |---|---|---|---|---|
  | Gemini 3.5 Flash Lite | 15 | 250K | 500 | Primary extraction model |
  | Gemini 3.1 Flash Lite | 15 | 250K | 500 | App fallback only (separate quota) |
  | Gemma 4 31B | 30 | 16K | 14,400 | Second-model evaluation arm |
  | Gemma 4 26B | 30 | 16K | 14,400 | Spare |
  | Gemini Embedding 2 | 100 | 30K | 1,000 | Not used |
  | Gemini 3.8 / 3.6 / 3 / 2.5 Flash, 4 Hydrogen | 5 | 250K | 20 | Not used (20 requests/day) |

- From Google's public documentation (accessed 2026-11-16; aistudio.google.com/docs/rate-limits):
  - Limits are "applied per project, not per API key".
  - Daily quotas "reset at midnight Pacific time".
  - TPM is labelled "Tokens per minute (input)".
  - "Specified rate limits are not guaranteed and actual capacity may vary."
  - The per-model free-tier numbers are not on that page; the console table above is the source.

## Decision
1. **Provider:** Gemini API free tier, called only from the backend through the provider-independent `ModelAdapter` (`adapters/model/gemini.py`, REST over the existing httpx client; no Google SDK). The Mistral adapter stays in the code as a dormant, unverified option.
2. **REST surface: `generateContent`** (`POST /v1beta/models/{model}:generateContent`, header `x-goog-api-key`). It is stateless.
   - Google's docs call it "legacy", but it "remains fully supported", with no end date given.
   - The recommended Interactions API (`/v1beta/interactions`) stores each request server-side by default (about 1 day on the free tier) unless `store=false` is sent. That is a further reason to prefer the stateless call.
3. **Models:** primary `GEMINI_PRIMARY_MODEL` (Gemini 3.5 Flash Lite); app fallback `GEMINI_FALLBACK_MODEL` (Gemini 3.1 Flash Lite); second evaluation arm `GEMINI_SECOND_ARM_MODEL` (Gemma 4 31B). Exact IDs are confirmed with `GET /v1beta/models` in the first approved live run.
4. **Model ID rule** (replaces "pinned dated version"):
   - Use the provider's stable model ID. Never use IDs containing `latest`, `preview`, `exp` or other moving aliases. Use a dated version whenever the provider offers one.
   - Record the API-returned `modelVersion` on every call. If it differs from the version verified live (`*_VERIFIED_VERSION` in config), the job pauses with `model_version_changed` until a person updates the verified version.
   - The evaluation runner refuses to mix model versions within a run.

   This matters because Google's docs show that a stable ID can be re-routed: "Effective December 1, 2026, all API requests to `gemini-2.5-flash` will automatically route to `gemini-3.5-flash-lite`."
5. **Limits:**
   - Per-model RPM, TPM and RPD limiters run in the gateway.
   - Each call reserves its estimated input tokens before sending; usage is reconciled with the provider-reported counts afterwards.
   - TPM counts input tokens only, as the docs label it. Output and thinking tokens are recorded and shown in `/usage`.
   - Daily usage is computed from `model_calls` rows over the Pacific-time day, so it survives restarts.
   - The monthly token budget stays as an overall guard.
6. **Fallback:**
   - The app may fall back from the primary to the fallback model when the primary's daily quota is exhausted. The model used is recorded on every field.
   - The evaluation runner never falls back; it pauses, so no arm mixes models.
7. **Thinking:** `thinkingLevel: MINIMAL` by default (Flash Lite's documented default is "On (minimal)"; fully off is not documented). Thought tokens are recorded. `thinkingBudget: 0` is tested live in Step 3.
8. **Page text without Mistral's OCR endpoint:**
   - Text-layer PDF pages use pypdf, as before.
   - Image pages and scanned PDF pages are rendered one page at a time with pypdfium2 (inside the existing sandbox).
   - Two configurable, page-scoped routes:
     - **(a) Tesseract OCR text** → `document_pages` (source `ocr`) → the text extraction prompt.
     - **(b) The page image is sent to the model.** Excerpts are verified against Tesseract text when it is available. Otherwise the field is uncertain ("not independently verifiable"), and it is never verified against the model's own transcription.
9. **Response cache:**
   - Model outputs are cached locally, keyed by document SHA-256, page, provider, model, verified model version, prompt version, schema version and attempt.
   - Cache hits cost no quota and are recorded as cache hits.
   - Cache content never appears in logs, audit events or exports beyond what the fields already expose.
10. **Licences:**
    - Tesseract and its Homebrew dependencies include GPL components (`lzo`, `gettext`, `fribidi`). This is allowed because Tesseract runs as a separate command-line process, not linked, imported or redistributed (CLAUDE.md rule 11).
    - **Publishing a container image that contains Tesseract would count as redistribution and needs a new decision.**
    - pypdfium2 (Apache-2.0 OR BSD-3-Clause; bundled PDFium component licences checked in the wheel) is a runtime Python dependency.

## Risks and mitigations
| Risk | Mitigation |
|---|---|
| Google has cut free limits before; limits "are not guaranteed" | Limits are configuration, not code; quota exhaustion pauses and resumes after the reset; the evaluation is resumable and throttled |
| Lite or preview models get retired or re-routed | Stable IDs only; the returned `modelVersion` is checked against the verified version and the job pauses on a change; the adapter is provider-independent |
| The free tier may use inputs to improve Google's products, and human reviewers may read them | Synthetic or public documents only (rule 6); live-mode notice in the README |
| Gemma may lack image input or structured output | Checked in the first live run; if missing, Gemma is evaluated on the text routes only and the report says so |
| Safety filters may block pages | A blocked page fails with its reason and gets an extraction-failure exception; nothing is guessed |
| A free-tier project may need verification (`FREE_TIER_VERIFICATION_REQUIRED`) or billing | Jobs pause with a visible reason; billing is never added. Anything that requires billing stops the work and is reported |

## What we lose
Mistral's dedicated OCR endpoint. Page text for scans now comes from local Tesseract (route a), or the model reads the page image directly (route b), with excerpts verified only against independent Tesseract text.

## Alternatives considered
- **Paid Mistral plan:** costs money; rejected.
- **Interactions API:** recommended by Google but stores requests by default; `generateContent` keeps the call stateless.
- **Google GenAI SDK (`google-genai`):** adds a dependency tree for little benefit over REST plus the existing gateway.
- **No OCR:** scanned pages would never have independently verifiable excerpts.

## Consequences
- Configuration, spec, runbook, threat model and README name Gemini as the provider. The Mistral settings remain for the dormant adapter only.
- Every adapter shape is "per docs, unverified until the first live call" (Phase 3c Step 3).
