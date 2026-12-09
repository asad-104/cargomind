# CargoMind — Performance and cost budgets

Measured figures only. Every number below is traced to a committed file; where nothing was measured, that is stated. Per-bundle, per-document and per-call figures are the recorded totals divided by the split sizes in the pre-registration (dev: 20 bundles, 92 documents, 101 pages; held-out: 30 bundles, 128 documents, 141 pages).

**Cost: $0.** Every model call used the Gemini API free tier (CLAUDE.md rule 4); no billing is enabled. The constraints are therefore quota and time, not money.

## 1. Model calls: latency, calls and tokens

Model: `gemini-3.5-flash-lite` for every figure here (versions per call recorded in the source files). Latency is per request, measured by the evaluation harness from send to response.

| Run (source) | Arm | Requests | Requests / bundle | Requests / document | Input tokens (total; / bundle; / document) | Output tokens (total; / bundle; / document) | Latency median | Latency p95 |
|---|---|---|---|---|---|---|---|---|
| Held-out, 2026-11-30 (`docs/evaluation/heldout-1.json`) | A full workflow, page-scoped | 141 (141 succeeded) | 4.70 | 1.10 | 99,425; 3,314; 777 | 174,167; 5,806; 1,361 | 2,981 ms | 5,621 ms |
| | A−P whole-document prompts | 128 (128 succeeded) | 4.27 | 1.00 | 97,291; 3,243; 760 | 164,605; 5,487; 1,286 | 2,832 ms | 7,977 ms |
| | C LLM as checker | 31 (30 succeeded, 1 rate-limited) | 1.03 | — | 225,488; 7,516; — | 7,774; 259; — | 1,617 ms | 2,469 ms |
| Dev pass 3 (`docs/evaluation/dev-pass-3.json`) | A full workflow, page-scoped | 102 (101 succeeded, 1 failed) | 5.10 | 1.11 | 71,044; 3,552; 772 | 110,717; 5,536; 1,203 | 4,426 ms | 8,149 ms |
| | A−P whole-document prompts | 92 (92 succeeded) | 4.60 | 1.00 | 69,906; 3,495; 760 | 103,719; 5,186; 1,127 | 3,637 ms | 6,599 ms |
| | C LLM as checker | 20 (20 succeeded) | 1.00 | — | 141,689; 7,084; — | 7,666; 383; — | 2,357 ms | 3,404 ms |

### Reading the table

- **Per page call (arm A):** about 1 request per page. That is 141 requests for 141 held-out pages, and 102 for 101 dev pages (the extra one was a failed request).
- **Tokens per call (held-out):** about 705 input and 1,235 output tokens.
- **Retries, truncation and thinking:** none in either run (`retry_calls` 0, `truncated_calls` 0, `thought_tokens` 0 for every arm).
- **Arm B (deterministic baseline)** makes no model calls. Arms A−R and A−V reuse arm A's cached responses, so they send no requests.
- **Whole run totals:**
  - **Held-out:** 300 requests and 422,204 input tokens across all arms, plus 1 `models.list` request, with 0 pauses and no HTTP 5xx (`heldout-1.json` → `usage`).
  - **Dev pass 3:** 214 requests and 282,639 input tokens, 1 HTTP 5xx and 0 pauses (`dev-pass-3.json` → `usage`).
- **Run time:** about 18 minutes for the whole of dev pass 3, with 0 pauses (`docs/evaluation/dev-pass-3.md`, "Pace"). The held-out run's wall-clock time was not recorded in a committed file.
- **Comparing the runs:** the held-out latency was lower than dev's, on a different day; the samples were not paired, so the difference is not attributed to anything.

## 2. Budgets against measured use

The limits are the free-tier values recorded on 2026-11-13, held as configuration (`backend/src/cargomind/config.py`). Measured use comes from section 1.

| Budget | Limit (config default) | Measured use | Headroom |
|---|---|---|---|
| Requests per day, primary model | 500 (`GEMINI_PRIMARY_RPD`) | 300 for the whole held-out run (all arms); 141 for arm A alone | The full held-out workflow fits in one day's quota |
| Requests per minute | 15 (`GEMINI_PRIMARY_RPM`) | Throttled to the limit; 1 HTTP 429 in the held-out run (arm C), recovered by backoff | — |
| Input tokens per minute | 250,000 (`GEMINI_PRIMARY_TPM`) | Largest single request: arm C, about 7,300 input tokens on average (held-out) | Not near the limit |
| Monthly tokens: input, output and thought tokens, from both the app and evaluation (ADR 0041) | 20,000,000 (`MODEL_MONTHLY_TOKEN_BUDGET`) | 3,314 input + 5,806 output tokens per held-out bundle in arm A, so about 9,100 per bundle | About 2,000 bundles a month at that rate (a derived estimate, not a measurement) |
| Model attempts per page | 3 (`BUDGET_ATTEMPTS_PER_PAGE`) | 0 retries in both runs | — |
| Model calls per document | 40 hard cap (`BUDGET_HARD_CAP_PER_DOCUMENT`) | 1.10 per document (held-out, arm A) | — |

## 3. Frontend frame times

Source: `docs/performance/ui-frames-2026-12-09.json`, written by `make perf-frames` (Playwright motion checks, headless, on the 8 GB Apple-silicon development Mac). All 28 tests passed. The figures are milliseconds between animation frames.

| Measure | Chromium | WebKit |
|---|---|---|
| Idle frame interval (the browser's own cadence) | 16.7 | 33 |
| Drawer transition: median / max | 16.7 / 33.3 | 33 / 121 |
| Gallery scroll: median / p95 / max | 16.7 / 16.7 / 16.8 | 33 / 49 / 62 |
| Drawer reverses mid-way at (ms after the click) | 101 | 293 |

- **Chromium** holds 60 fps while scrolling (p95 equals one frame) and through the drawer transition (at most one dropped frame).
- **Headless WebKit** runs at 30 fps even when idle, so its medians reflect its own cadence. Its drawer maximum of 121 ms is one long first frame, which the reversal test tolerates by triggering on position rather than time.
- **Scope:** these are headless figures. Headed Safari was not measured.

## 4. Not measured

The following were not measured, so no figure is given:
- end-to-end processing time per document inside the app (upload to all pages done);
- upload and PDF probe latency;
- Tesseract time per page;
- API response times;
- memory use of the running app.

The PDF parse and Tesseract memory caps are enforced limits, not measurements (see [runbook.md](runbook.md) section 12 and [limitations.md](limitations.md)).

## 5. Reproducing

- **Model-call figures:** re-scoring a recorded dev run (`python -m eval.report --run-id dev-pass-3`, [runbook.md](runbook.md) section 11) recomputes them from the local run cache with no model calls. The held-out run is never re-run.
- **Frame figures:** `make perf-frames` writes a new dated file. Earlier files are kept.
