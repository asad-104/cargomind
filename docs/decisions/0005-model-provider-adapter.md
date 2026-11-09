# ADR 0005 — Model provider adapter and pinned Mistral model

**Status:** Proposed (depends on Mistral console facts not yet provided)

## Context
The only AI provider is the Mistral API, called from the backend. Tests must run without the network. Every extracted field must record provider, model, model version and prompt version. CLAUDE.md requires a pinned dated model version, never `-latest`.

## Decision (proposed)
- Define a `ModelProvider` Protocol (`complete_structured(prompt, json_schema, …) → result + usage`) with two implementations: `MistralProvider` (plain `httpx` against the REST API) and `FakeProvider` (tests).
- Config comes from the environment only: `MODEL_PROVIDER`, `MODEL_NAME`, `MODEL_VERSION`, `MODEL_BASE_URL`, `MISTRAL_API_KEY`, `MODEL_TIMEOUT_SECONDS`, `MODEL_TEMPERATURE`, `MODEL_MAX_OUTPUT_TOKENS`, `MODEL_RATE_LIMIT_RPS`, `MODEL_MONTHLY_TOKEN_BUDGET`.
- Startup fails if the model name ends in `-latest` or the version is empty.
- Start with a small model; switch to a larger one only if evaluation on the dev split shows a measurable gain (recorded as a deviation if after freeze).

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
- All tests except `integration`-marked ones run offline.
- Model changes are a config change plus a recorded deviation, never a code change in the pipeline.
