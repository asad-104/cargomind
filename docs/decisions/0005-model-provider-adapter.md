# ADR 0005 — Model provider adapter and pinned Mistral model

**Status:** Superseded by ADR 0026 (2026-11-16; switch to the Gemini API free tier). Kept for history.
**Updated:** 2026-11-11 (Phase 3a): implementation notes and public documentation consulted.

## Context
The only AI provider is the Mistral API, called from the backend. Tests must run without the network. Every extracted field must record provider, model, model version and prompt version. CLAUDE.md requires a pinned dated model version, never `-latest`.

## Decision (proposed)
- A provider-independent `ModelAdapter` Protocol (`backend/src/cargomind/adapters/model/base.py`):
  - `chat_json(ChatRequest) → ChatResult` (content plus provider-reported token usage)
  - `ocr(bytes, media_type, pages) → OcrResult`

  Two implementations: `MistralAdapter` (plain `httpx`) and `FakeModelAdapter` (tests).
- Rate limiting, 429 backoff, budget and quota pauses, and ModelCall records live in `services/model_gateway.py`, not in the adapter. Every provider, and the fake, therefore get identical behaviour (ADR 0006, 0024).
- Config comes from the environment only:
  - `MODEL_PROVIDER`, `MODEL_NAME` (family label, e.g. `mistral-small`), `MODEL_VERSION` (the pinned dated model ID sent to the API, e.g. `mistral-small-2506`)
  - `OCR_MODEL_NAME`, `OCR_MODEL_VERSION` (ADR 0007)
  - `MODEL_BASE_URL`, `MISTRAL_API_KEY`, `MODEL_TIMEOUT_SECONDS`, `MODEL_TEMPERATURE`, `MODEL_MAX_OUTPUT_TOKENS`, `MODEL_RATE_LIMIT_RPS`, `MODEL_MONTHLY_TOKEN_BUDGET`
- Settings validation rejects any model name or version containing `latest`, and any version without a 4-digit date part. The adapter rejects `latest` again on construction.
- If the key, name or version is missing, the app starts, and jobs that need the model pause with `model_unconfigured`.
- Start with a small model; switch to a larger one only if evaluation on the dev split shows a measurable gain (recorded as a deviation if after freeze).

## Public documentation consulted (read-only, accessed 2026-11-11)
| URL | What it confirmed |
|---|---|
| https://docs.mistral.ai/api/ | `POST /v1/chat/completions` exists; request fields `model`, `messages`, `temperature`, `max_tokens`, `response_format`; `{"type": "json_schema"}` "enables JSON schema mode"; response fields `id`, `model`, `object`, `created`, `choices`, `usage` |
| https://docs.mistral.ai/api/endpoint/chat | Full request field list (incl. `response_format`, `random_seed`, `stream`); example response with `finish_reason: "stop"`; example `usage` shown as `{}` |
| https://docs.mistral.ai/api/endpoint/ocr | `POST /v1/ocr`; request `model`, `document` (`{"type": "document_url", "document_url": …}` in the example), `pages` (0-based), `include_image_base64`; response `pages[].index`, `pages[].markdown`, `pages[].images`, `pages[].dimensions`, `model`, `usage_info.pages_processed`, `usage_info.doc_size_bytes` |
| https://docs.mistral.ai/capabilities/structured-output/custom_structured_output/ | Custom schemas are recommended over JSON mode; no request details on the page |

**Not found in the pages accessed. Implemented as assumptions and unverified until the first live call (3c):**
1. `response_format.json_schema` sub-fields: `{name, schema, strict}`.
2. Assistant content location: `choices[0].message.content`, a string (list-of-chunks content is joined defensively).
3. Usage field names: `usage.prompt_tokens`, `usage.completion_tokens`. If absent, usage is recorded as unknown, never as zero.
4. Which JSON Schema features are accepted (the schemas use `$defs`/`$ref`, `anyOf` with `null`, `additionalProperties: false`).
5. OCR: whether a base64 `data:` URL is accepted in `document_url`, and the image variant's field name (assumed `{"type": "image_url", "image_url": …}`).
6. Error responses. Assumed mapping: 429 = rate limit (quota if the body mentions quota or limit exhaustion); 401/403 = auth; 408/504 = timeout; other 5xx = server error; other 4xx = bad request. Response bodies are never logged or put into error messages.
7. Whether `Retry-After` is sent on 429, and in which form (seconds assumed).

## Open facts (to confirm in the Mistral console before Accepted)
1. Which models are available on the free tier, and their exact dated identifiers.
2. Whether the chosen small model supports JSON-schema structured output.
3. Actual rate limits for the account: requests/s, tokens/min, tokens/month (reported ~1 req/s, 500k tokens/min, 1B tokens/month; unverified).
4. Deprecation or retirement dates for the chosen model.
5. Whether usage (token counts) is returned on every response.
6. Data-use terms on the free tier (training on inputs), to state in the README.

## Alternatives considered
- **Official `mistralai` SDK:** convenient, but a larger dependency surface; plain `httpx` keeps the adapter thin and easy to mock. Can be revisited.
- **Provider abstraction libraries (e.g. LiteLLM):** much larger, multi-provider scope we do not need.
- **`-latest` aliases:** silently change behaviour; forbidden.

## Consequences
- All tests except `integration`-marked ones run offline. Adapter tests use `httpx.MockTransport` only.
- Model changes are a config change plus a recorded deviation, never a code change in the pipeline.
- The first live run (3c) must check items 1–7 above, set `SHAPES_VERIFIED = True` in `adapters/model/mistral.py`, and update this ADR.
