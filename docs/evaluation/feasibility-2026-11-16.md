# Feasibility test, 2026-11-16 — not an evaluation result

This is a small live check of the Gemini free-tier adapter on three synthetic pages. It
answers "does it work, and what do the API responses look like", not "how well does
CargoMind perform". The pages are hand-made, there are only a few runs, and the
pre-registered evaluation (Phase 4) is a separate, larger exercise.

- Script: [`eval/feasibility.py`](../../eval/feasibility.py) — real `GeminiAdapter` and `ModelGateway` in evaluation mode (no fallback, no cache), with hard caps enforced before every HTTP request.
- Raw requests and responses for every call (synthetic content only, no API key): [`feasibility-2026-11-16-outputs.json`](feasibility-2026-11-16-outputs.json) (`cached_outputs`).
- Accuracy after the normalization fix found in this test is computed offline from those cached outputs; no extra calls were made.
- Schema validity is reported as **valid on first attempt** (as returned) and **valid after allowed repair** (an allowlisted syntactic repair, ADR 0029), separately. Both were recomputed offline with `eval/feasibility.py --rescore` (`rescored_after_repair_allowlist` in the outputs file); no extra calls were made.

## Usage vs approved caps

| | Used | Cap |
|---|---|---|
| `generateContent` requests, primary (Gemini 3.5 Flash Lite) | 14 | 22 |
| `generateContent` requests, Gemma 4 31B | 8 | 8 (cap reached; the run stopped before a 9th request) |
| `generateContent` requests, fallback | 0 | 0 |
| Total `generateContent` requests | 22 | 30 |
| Provider-reported input tokens | 8,757 | 150,000 |
| `models.list` | 2 runs (no tokens) | — |

The first run stopped after `models.list` with no `generateContent` call, because no model has the display name "Gemma 4 31B". The second run accepted the exact stable ID `models/gemma-4-31b-it` (display name "Gemma 4 31B IT").

## Models (from `GET /v1beta/models`)

| Role | Exact ID | `version` | Input limit | Output limit | Methods | Thinking |
|---|---|---|---|---|---|---|
| Primary | `gemini-3.5-flash-lite` | `3.5-flash-lite-07-2026` | 1,048,576 | 65,536 | generateContent, countTokens, createCachedContent, batchGenerateContent | yes |
| Fallback | `gemini-3.1-flash-lite` | `3.1-flash-lite-05-2026` | 1,048,576 | 65,536 | generateContent, countTokens, createCachedContent, batchGenerateContent | yes |
| Second arm | `gemma-4-31b-it` | `001` | 262,144 | 32,768 | generateContent, countTokens | yes |

None of the three IDs contains `latest`, `preview` or `exp`. Moving aliases such as `gemini-flash-latest` also appear in the list, and the config validator rejects them.

## Pages (synthetic; ground truth by construction)

| Page | Source of text | Ground-truth fields |
|---|---|---|
| Commercial invoice with a 3-row line-item table | PDF text layer | 26 |
| Bill of lading | PDF text layer | 10 |
| Packing list, noisy scan (2% salt-and-pepper noise plus blur; image only, no text layer), rendered at 150 DPI to 1241×902 px | route (a): Tesseract 5.5.4 text; route (b): the page image | 27 |

## Results, primary model (Gemini 3.5 Flash Lite, `thinkingLevel: MINIMAL`)

Accuracy is the share of ground-truth fields whose normalized value equals the truth. "Verified" counts excerpts found on independent page text (the text layer, or Tesseract text for the scan).

| Page / route | Run | Accuracy | Valid on 1st attempt | Valid after allowed repair | Retries | Input / output / thought tokens | Latency | Finish | Excerpts verified |
|---|---|---|---|---|---|---|---|---|---|
| Invoice (text) | 1–3 | 26/26 (1.000) each run | 3/3 | 0/3 | 0 | 446 / 988–1,195 / not reported | 3.1–3.5 s | STOP | 26/26 |
| Bill of lading (text) | 1–3 | 10/10 (1.000) each run | 3/3 | 0/3 | 0 | 349 / 397 / not reported | 1.6–3.4 s* | STOP | 10/10 |
| Packing list, route (a) Tesseract | 1–3 | 24/27 (0.889) each run† | 3/3 | 0/3 | 0 | 434 / 1,004 / not reported | 2.7–3.1 s | STOP | 27/27 |
| Packing list, route (b) image | 1–3 | 27/27 (1.000) each run | 3/3 | 0/3 | 0 | 1,253 (image 1,092, text 161) / 999 / not reported | 3.4–4.3 s | STOP | 23/27‡ |
| Invoice with `thinkingBudget: 0` | 1 | — | — | — | — | — | — | HTTP 400 `INVALID_ARGUMENT` | — |

\* Bill of lading run 1 includes one HTTP 503 `UNAVAILABLE` ("high demand"), retried by the gateway; that is the 14th primary request.
† As first recorded: 23/27 (0.852). The 4th miss, `640.5kg` with the unit attached, exposed a normalization bug: units attached to the number were not recognised. That is fixed, with tests, in this commit. The remaining 3 misses are line descriptions where **Tesseract** dropped spaces or added a full stop (`M8.`, `40mm`, `25mm`); the model copied the OCR text faithfully.
‡ The 4 excerpts that cannot be verified are values the model read correctly from the image, but Tesseract misread (for example `‘Gross Weight: 1,250.5.kg`). Being uncertain here is the intended, conservative outcome: these fields would go to Needs review.

**Run-to-run variation:** at `temperature: 0`, all three runs of each page/route returned identical field values and identical input/output token counts. Only the invoice output length varied (988 vs 1,195 tokens, from whitespace and formatting).

## Results, Gemma 4 31B (`gemma-4-31b-it`)

| Probe | Outcome |
|---|---|
| `systemInstruction` + `responseJsonSchema` (converted invoice schema), invoice text, no `thinkingConfig` | Accepted. Valid on first attempt, 26/26 correct, 446 input / 988 output tokens, thought tokens not reported |
| Same plus `thinkingConfig: {thinkingLevel: MINIMAL}` | Accepted. Valid on first attempt, 26/26 correct, thought tokens not reported |
| Page image (route b), no `thinkingConfig` | The image was accepted, counted as **258** image tokens (Flash Lite: 1,092 for the same image). The answer was JSON with one unpaired trailing ```` ``` ```` fence. As recorded at run time it was **invalid** (not valid on first attempt), and the retry hit the Gemma request cap. Under the allowlist extended by ADR 0029 it is **valid after allowed repair** (`strip_trailing_code_fence`): 27/27 correct, 23/27 excerpts verified (recomputed offline) |
| Reliability | 5 of 8 Gemma HTTP requests failed: 500 `INTERNAL` ×2, 503 `UNAVAILABLE` ×3 ("high demand"). The gateway's backoff recovered each call, but end-to-end latency was 65–104 s per call |

No per-model configuration change is needed: Gemma accepts `systemInstruction`, `responseJsonSchema` and `thinkingConfig`. Its default stays `omit`, since neither setting reported thought tokens.

## Shapes: verified live, changed, or still unverified

| Item (from Step 2's "unverified" list) | Status |
|---|---|
| Endpoint `POST /v1beta/models/{model}:generateContent`, header `x-goog-api-key` | **Verified live** |
| `systemInstruction` field (generateContent) | **Verified live**, both models |
| `responseMimeType` + `responseJsonSchema` with our converted schema (inlined `$defs`, type arrays for nullable) | **Verified live**. Accepted by both models. Flash Lite: valid on first attempt 12/12. Gemma: valid on first attempt 2/3 (both text pages), valid after allowed repair 1/3 (the image: a trailing code fence) |
| `thinkingConfig.thinkingLevel` | **Verified live**, both models |
| `thinkingConfig.thinkingBudget: 0` | **Changed: rejected** by `gemini-3.5-flash-lite` (HTTP 400 `INVALID_ARGUMENT`). Do not configure `budget:0` for the primary |
| `usageMetadata.promptTokenCount` / `candidatesTokenCount` | **Verified live** |
| `usageMetadata.thoughtsTokenCount` | **Absent** in every response (`MINIMAL` and `omit`); recorded as unknown, not zero. Whether thought tokens count toward TPM: still unverified |
| `usageMetadata.promptTokensDetails` (per-modality counts) | **New, verified live**: `[{modality: TEXT|IMAGE, tokenCount}]` |
| `modelVersion` | **Verified live, with a caveat**: it returns the model ID (`gemini-3.5-flash-lite`, `gemma-4-31b-it`), not the dated version shown by `models.list` (`3.5-flash-lite-07-2026`) |
| `finishReason` | `STOP` observed; safety and other values not observed (still unverified live) |
| Error body format | **Verified live: classic** `{"error": {"code": <int>, "message", "status"}}` for 400 `INVALID_ARGUMENT`, 500 `INTERNAL` and 503 `UNAVAILABLE`. The snake_case format was not observed; both stay handled |
| 429 per-minute vs daily (`quota_exceeded`), `Retry-After`, `RetryInfo` | Still unverified (no 429 occurred) |
| `inlineData` page image | **Verified live**, both models |
| Image token count | **Changed vs docs**: 1,092 tokens for 1241×902 px on Flash Lite, which is not a multiple of 258. Our reservation (1,548) overestimates by 42%, which is safe. Gemma: 258 |
| Text token estimate (≈4 characters/token) | Underestimates by 9–18% (e.g. 391 estimated vs 446 actual). The JSON schema itself does not appear to be counted in `promptTokenCount` |
| `models.list` paging | Still unverified: 64 models were returned; whether a second page was fetched was not recorded |
| `FREE_TIER_VERIFICATION_REQUIRED`, billing errors | Not encountered (still unverified) |

## Summary of schema validity (first attempts)

| Model | Valid on first attempt | Valid after allowed repair | Invalid |
|---|---|---|---|
| Gemini 3.5 Flash Lite | 12 | 0 | 0 |
| Gemma 4 31B | 2 | 1 | 0 (1 as recorded at run time, before ADR 0029) |

## Findings and decisions (decided 2026-11-16, implemented offline)

1. **The model-version check cannot detect a re-route.** `modelVersion` echoes the model ID. **Decided (ADR 0028):** at app start and evaluation start, the dated `version` from `models.list` is compared with `GEMINI_*_LISTED_VERSION`; on a difference the model pauses with `model_version_changed`. Limitation: this only detects changes Google exposes in `models.list`.
2. **`thinkingBudget: 0` is rejected** by Flash Lite. Keep `MINIMAL` for the primary.
3. **Gemma's image output.** **Decided (ADR 0029):** the allowlist adds "strip a single unpaired trailing code fence", for all models, recorded on the field. Valid on first attempt and valid after allowed repair are reported separately.
4. **Gemma reliability.** 5 of 8 requests failed with 500/503 at 12:00 UTC on 2026-11-16. If that persists, a Gemma arm over about 375 pages could take many hours of wall time, because of backoff. Open; planned for in Phase 4.
5. **Text-token estimate.** **Decided:** a +20% margin on text-token estimates for TPM and budget reservation. The image estimate is unchanged.
6. **Route for pages without a text layer.** **Decided (ADR 0027):** route (b), page image, is the default. Route (a) gave 3 wrong values that passed excerpt verification (OCR errors copied faithfully); route (b)'s 4 disagreements with Tesseract were flagged uncertain.
7. **Fallback model** (Gemini 3.1 Flash Lite, 0 requests here). **Decided (ADR 0028):** disabled until both its verified and listed versions are set.
