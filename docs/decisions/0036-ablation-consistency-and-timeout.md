# ADR 0036 — Ablation consistency on failed pages; request timeout 120 s

**Status:** Accepted (2026-11-18)

**Supersedes in part:** ADR 0035, Consequences, "The 60-second request timeout is unchanged". All other decisions in ADR 0035 stand.

## Context
- **Ablations.** A−R and A−P did not treat a page with no usable answer the way A does.
  - **In A,** such a page gets a page-extraction-failure exception. A field absent from that document is then Not comparable (B1, ADR 0034).
  - **In A−R and A−P,** the page simply had no values. A field required on that document could therefore be predicted as Missing value.
  - **The problem.** These ablations then differed from A in a second factor besides the one they name (bounded retry; page-scoped prompts).
- **Timeout.** Answers may now be up to 8,192 output tokens (ADR 0035), so a 60-second request timeout could cut off complete answers that are still being generated.

## Decision
1. **Ablation consistency (evaluation tooling).** A page with no usable answer is a failed page in every ablation, exactly as in A. It gets a page-extraction-failure exception, and fields absent there are Not comparable, never Missing value.
   - **A−R:** a page whose first attempt gave no usable answer (invalid, truncated or missing) is marked failed, as if A had a budget of one attempt.
   - **A−P:** when the whole-document request gives no usable answer, every page of that document is marked failed.
   - **Scope.** Each ablation now differs from A only in its named factor. Documents that A does not extract (other/unknown) are unaffected.
2. **Request timeout 120 s.** This is the app default and `.env.example`. For the evaluation it is pinned in code (`EVAL_TIMEOUT_SECONDS`), like the output limit. A timeout still pauses the job (B2) and is not a failed attempt.

## Consequences
- **No pipeline change.** No prompt, schema, tolerance, rule, baseline or ground-truth change. Arm A's pipeline is unchanged, and so is B.
- **Ablation results.** A−R and A−P results from dev passes 1 and 2 are not comparable with dev pass 3 on Missing value keys.
