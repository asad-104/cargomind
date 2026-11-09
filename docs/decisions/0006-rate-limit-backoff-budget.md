# ADR 0006 — Rate limiting, 429 backoff, quota pause and token budget

**Status:** Accepted

## Context
The free tier has reported limits (≈1 req/s per model, unverified). Exceeding them yields HTTP 429. Quota exhaustion must pause work, never fail it or fabricate output. Token usage must be visible in the app.

## Decision
- **Rate limiter:** a client-side token bucket in the adapter at `MODEL_RATE_LIMIT_RPS`, shared by all calls (one worker, one process).
- **429 handling:** exponential backoff with full jitter *(default base 1 s, factor 2, cap 60 s, max 5 retries)*, honouring `Retry-After`. After the last retry the job is `paused` with `pause_reason=rate_limited` and `not_before` set.
- **Budget:** every response's token usage is stored on a `model_calls` record. Before each call the projected monthly total is checked against `MODEL_MONTHLY_TOKEN_BUDGET`. If it would exceed the budget, the job pauses with `budget_exhausted` until the next calendar month (UTC) or a raised budget.
- **Provider quota errors:** jobs pause with `provider_quota`.
- `GET /usage` and `GET /queue` expose usage and pause state, and the UI shows a token counter and the pause reason.

## Alternatives considered
- **No client limiter, rely on 429s:** wasteful and noisy, and risks account-level throttling.
- **Fail jobs on 429:** loses work and forces manual retries.
- **Third-party retry library (e.g. tenacity):** small, but the logic is simple and must integrate with pause state; written in-house and tested with a fake clock.

## Consequences
- Throughput is bounded by design; evaluation runs are slow but predictable.
- Usage numbers come from provider-reported usage only. If usage is missing from a response, the call is recorded as `usage_unknown` and never estimated silently.
