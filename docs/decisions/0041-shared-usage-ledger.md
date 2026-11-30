# ADR 0041 — One usage ledger for the app and every evaluation run

**Status:** Accepted (2026-12-01)

## Context
- **One quota, two blind counters.** The Gemini free tier gives one per-model RPM, input TPM and RPD quota per project. The app counted it from the `model_calls` table in its own database (ADR 0024, 0026). Each evaluation run counted only its own calls, in its run directory (`usage.json`) and its arm workspace databases.
- **The gap.** An evaluation run on the same day as app use could therefore push the two together past the daily quota, with neither side able to see it until the provider answered HTTP 429.
- **The visible symptom.** The Usage page said "evaluation runs are not counted".
- **What is now possible.** The evaluation is complete and the freeze is historical (`run-log.md`, 2026-11-30), so the evaluation harness may change. Recorded evaluation results do not change.

## Decision
1. **One store.** `services/usage_ledger.py` keeps every model call in a separate SQLite file, `USAGE_LEDGER_PATH`, defaulting to `<DATA_DIR>/usage-ledger.db`.
   - **Why a separate file:** the app database and each evaluation workspace database are different files, and all of them must share one record.
   - **Settings:** WAL mode and a busy timeout.
   - **Schema:** tracked by `PRAGMA user_version`. It is not an Alembic migration, because the ledger belongs to no single application database.
2. **Rows.** Each row holds the source, provider, model, status, estimated and provider-reported input, output and thought tokens, HTTP status and times.
   - **Source:** `app`, or `evaluation:<run id>`.
   - **Link:** `ref` points to the call's `model_calls` row.
   - **Never stored:** prompt or response text, document content or keys.
3. **Atomic reservation.** Before every request, the gateway checks the per-model limits and inserts a `reserved` row with the estimated input tokens, in one `BEGIN IMMEDIATE` transaction. So no two processes or threads can both take the last request of a minute or a day.
   - **After the call:** the row is completed with the provider-reported usage and the outcome, in the same step that writes the `model_calls` row.
   - **Refused before sending** (an evaluation cap, `request_sent = False`): the reservation is cancelled.
   - **Any other unexpected error:** the row counts as failed, because the request may have reached the provider.
4. **Counting rules are unchanged** (ADR 0026):
   - every request that may have reached the provider counts;
   - cache hits are recorded but never count;
   - TPM counts input tokens only, with a reservation's estimate counting until its call completes;
   - days follow midnight Pacific time.
5. **Readers.** These now read the ledger, not `model_calls`:
   - the gateway's RPM, TPM and RPD checks;
   - the monthly token budget, and its resume check at startup;
   - `GET /usage`.

   **The monthly budget covers every source.** It guards the one free-tier project, whoever spends it.

   `model_calls` stays the per-call provenance record in each database (ADR 0024): model version, prompt and schema version, latency and output status.
6. **Evaluation.** The runner's arm workspaces get their own data directories but are given the base `USAGE_LEDGER_PATH` explicitly, and their gateways write with source `evaluation:<run directory name>`. The feasibility harness writes as `evaluation:feasibility`. The evaluation's own hard caps (`eval/live.py`) stay in force on top.
7. **History.** At startup, the app imports its `model_calls` rows from the last 32 days, keyed by `ref`. It does this once, so a second import adds nothing and a call is never counted twice. Evaluation calls made before this ADR are not imported; they cannot affect any current day or month.
8. **Usage page.**
   - **Totals:** shows every source, with an app vs evaluation split per model today and for the month, and the requests and input tokens per evaluation run this month.
   - **Removed:** the "evaluation runs are not counted" caveat.

## Consequences
- The app and an evaluation run on the same machine cannot jointly exceed a model's RPM or RPD unseen. The one that would exceed waits, or pauses with `daily_quota_exhausted` until midnight Pacific, as before.
- **Tested** (`backend/tests/test_usage_ledger.py`):
  - the counting rules;
  - the shared RPM and RPD across sources;
  - atomic reservation across four processes;
  - a simulated day in which an app gateway and an evaluation gateway run in parallel threads with separate databases. Together they send exactly the daily quota, then both pause.
- **Limits:**
  - Calls from another machine, or from another tool using the same key, are still invisible until the provider answers HTTP 429. The existing backoff and pause handle that.
  - The ledger is per machine.
- Tests always use a per-test ledger (`USAGE_LEDGER_PATH` set in `conftest.py`), so no test writes the real one.
- **Ordering change:** the circuit-breaker check now runs before the reservation, so a pause for an unavailable model never holds a reserved request.
