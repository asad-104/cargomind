# CargoMind — Runbook (backend, Phase 2)

All commands run from the repository root. Python comes only from `uv` using Homebrew `python3.12` (`UV_PYTHON_DOWNLOADS=never`); the system `python3` (3.9) is never used.

## Setup and running

| Task | Command | Notes |
|---|---|---|
| Install locked environment | `make setup` | `uv sync --locked` against `backend/uv.lock` |
| Apply migrations | `make migrate` | `alembic upgrade head`; creates `data/cargomind.db` |
| Run the API | `make dev` | Migrates first, then serves on `127.0.0.1:8000`. `CARGOMIND_RELOAD=1 make dev` enables auto-reload (spawns a second process). |
| Fast tests | `make test` | Excludes `slow` and `integration` |
| All tests except real-API ones | `make test-all` | `integration` tests (real Gemini calls) never run without approval |
| Lint / format / types | `make lint`, `make format`, `make typecheck` | ruff, mypy (strict for `src/`) |
| Everything CI runs | `make check` | lint + typecheck + fast tests |

Configuration comes from the environment or `.env` (copy `.env.example`; never commit `.env`). Paths such as `DATA_DIR=data` and `DATABASE_URL=sqlite:///data/cargomind.db` are relative to the repository root, and `data/` is gitignored and not served by anything.

Model, budget and tolerance settings (defaults in `config.py`; design choices, not measurements): `MODEL_MAX_RATE_LIMIT_RETRIES` (5), `MODEL_BACKOFF_BASE_SECONDS` (1), `MODEL_BACKOFF_CAP_SECONDS` (60), `BUDGET_CLASSIFICATION_CALLS_PER_DOCUMENT` (1), `BUDGET_ATTEMPTS_PER_PAGE` (3), `BUDGET_HARD_CAP_PER_DOCUMENT` (40), `VALIDATION_LINE_TOLERANCE` (0.01), `VALIDATION_TOTAL_TOLERANCE_PER_LINE` (0.01), `RECONCILIATION_WEIGHT_RELATIVE_TOLERANCE` (0.005), `MIN_TEXT_LAYER_CHARS` (20).

Additional optional settings (defaults in `backend/src/cargomind/config.py`): `MAX_UPLOAD_BYTES` (20 MB), `MAX_PDF_PAGES` (50), `MAX_IMAGE_PIXELS` (50,000,000), `PDF_PARSE_TIMEOUT_SECONDS` (30), `PDF_PARSE_MEMORY_MB` (512), `PDF_DECOMPRESSION_LIMIT_BYTES` (200 MB), `WORKER_ENABLED` (true), `WORKER_POLL_SECONDS` (1), `LOG_LEVEL` (INFO). These defaults are design choices, not measurements.

## Synthetic example data (scratch database, for viewing and screenshots)

`backend/scripts/seed_synthetic_examples.py` copies real recorded results for a few DEV bundles (default dev-01, dev-02, dev-08, dev-14 and dev-16, from `eval/runs/dev-pass-3/A`) into a new, empty scratch directory.
- **What it reads.** The run's database through a temporary copy, so the run directory is never written. It never reads held-out data.
- **What it refuses.** The app's `data/` directory and any non-empty target.
- **What it does not do.** It makes no model call and invents no value. Model-call records are not copied, so the Usage page counts only calls this app makes.
- **Labels.** Seeded shipments are labelled "Synthetic example" in the UI.
- **Simulated failure fixture (dev-15).** Dev pass 3 had no failed page, so dev-15 is processed by the app's own pipeline instead of copied: every page is answered from dev pass 3's recorded model output, except doc2.pdf page 1, where a fake model returns unusable output until the page fails. It is labelled "Simulated failure (fixture)" and no value is invented.

Seed a scratch database:

```bash
PYTHONPATH=backend/src backend/.venv/bin/python backend/scripts/seed_synthetic_examples.py --out /tmp/cargomind-scratch
```

Run the app on it with no model key, so uploads pause with "No model set up":

```bash
cd /tmp/cargomind-scratch && env -u GEMINI_API_KEY -u MISTRAL_API_KEY \
  DATABASE_URL=sqlite:////tmp/cargomind-scratch/cargomind.db DATA_DIR=/tmp/cargomind-scratch/data \
  API_PORT=8000 PYTHONPATH=$OLDPWD/backend/src uv run --project $OLDPWD/backend python -m cargomind
```

Then start `npm run dev` in `frontend/` and open http://localhost:5173/shipments.
- **Document Inspection.** Open a shipment, then a document row (`/shipments/<shipment id>/documents/<document id>`).
  - dev-02 has text-layer pages.
  - dev-08 has scanned (OCR) pages, so its evidence boxes come from Tesseract word boxes. Tesseract must be installed.
  - dev-15 has a page whose extraction failed (the simulated failure fixture); dev-16 has multi-page scans.
  - dev-01 has a three-page document.
- **Reconciliation, Exceptions, Approve.** The shipment's Reconciliation and Exceptions tabs, the global Exceptions page in the sidebar, and the Approve button in the shipment header.
- **Audit, Export, work lists.** The shipment's Audit tab and Export button; Documents, Review queue and Activity in the sidebar; Usage and Settings under System.
- **Review fixtures.** `--review-fixtures` adds states that no recorded run contains, made through the app's services by "Fixture reviewer (seed script)": on dev-08 a corrected destination (recorded "Ningbo", printed "Port Antwerp, Belgium") with a separate AI proposal and source-changed exceptions; on dev-01 an approval removed by a later finalization. Playwright seeds with it; leave it off for a plain demo.
- **Playwright.** It starts its own seeded backend (with `--review-fixtures`) on port 8798, with Vite on 5198, in a temporary directory.
- **Without the recorded run.** If the recorded run is not on the machine (for example in a clean clone), that backend starts empty and the populated Shipments tests skip with that reason.
- **Results.** Each Playwright run's JSON results are kept in `frontend/playwright-results/`, which is gitignored.

## OCR (Tesseract)

Pages without a text layer are rendered with pypdfium2 and read with Tesseract, which runs as a separate process (ADR 0026, CLAUDE.md rule 11). Install it with `brew install tesseract` (macOS) or `apt install tesseract-ocr` (CI, Debian/Ubuntu). Tests that need the real binary skip with a stated reason when it is missing. By default (`PAGE_IMAGE_ROUTE=image`, ADR 0027) the page image goes to the model and Tesseract text is used only to verify excerpts; values Tesseract cannot confirm stay uncertain. `PAGE_IMAGE_ROUTE=tesseract` sends the OCR text to the model instead (route a).

## Database backup

```
make backup-db
```

Uses SQLite's online backup API (`sqlite3.Connection.backup`), so it is consistent even while the app is running. Output: `data/backups/cargomind-<UTC timestamp>.db`. A custom path: `uv run --project backend python -m cargomind.cli backup-db --out <path>` (with `PYTHONPATH=backend/src`, which the Makefile sets).

Restore: stop the app, then copy the backup over `data/cargomind.db` and delete any `data/cargomind.db-wal` and `data/cargomind.db-shm` files.

## Database reset (destructive)

```
make reset-db CONFIRM=yes
```

Deletes the database (including WAL/SHM files), `data/uploads/` and `data/tmp/`, then re-runs migrations. Backups in `data/backups/` are kept. Without `CONFIRM=yes` the target refuses and exits with status 2. This is the only operation that removes audit events.

## Deleting a shipment (data retention)

```
curl -X DELETE http://127.0.0.1:8000/api/v1/shipments/<shipment_id>
```

Deletes the shipment, its documents, jobs and stored files. Audit events are kept (spec AC-43). Returns HTTP 409 if one of its documents is being processed at that moment.

## Review, reprocess and export (Phase 3b)

- Reprocess a document (reuses stored page text; add `"force_ocr": true` to repeat OCR):
  `curl -X POST http://127.0.0.1:8000/api/v1/documents/<id>/reprocess -H 'Content-Type: application/json' -d '{"reviewer": "Name"}'`
- Delete a failed document (only `failed`/`rejected`; reviewer and reason required):
  `curl -X DELETE http://127.0.0.1:8000/api/v1/documents/<id> -H 'Content-Type: application/json' -d '{"reviewer": "Name", "reason": "unreadable scan"}'`
- Export: `GET /api/v1/shipments/<id>/export?format=json|csv`. An export is never an approval: check `approval.approved` and the exception list.
- The export JSON Schema lives in `docs/schemas/export-v1.schema.json` and is generated from the export models. After changing them, regenerate it with
  `PYTHONPATH=backend/src uv run --project backend python -m cargomind.cli export-schema`. A test fails if the committed file is out of date.

## Checking the service

```
curl -s http://127.0.0.1:8000/api/v1/health
curl -s http://127.0.0.1:8000/api/v1/queue
curl -s http://127.0.0.1:8000/api/v1/usage
```

From Phase 3a the worker runs the pipeline. Pause reasons shown by `/queue` and `/health`:

| `pause_reason` | Meaning | Resumes |
|---|---|---|
| `model_unconfigured` | `GEMINI_API_KEY`, `GEMINI_PRIMARY_MODEL` or `GEMINI_PRIMARY_VERIFIED_VERSION` not set | At the next app start once configured |
| `rate_limited` | HTTP 429 persisted after `MODEL_MAX_RATE_LIMIT_RETRIES` | Automatically at `resume_at` |
| `budget_exhausted` | The next call would exceed `MODEL_MONTHLY_TOKEN_BUDGET` | Next calendar month (UTC), or at app start if the budget was raised |
| `provider_quota` | Provider reported quota exhaustion | At `Retry-After`, else next month |
| `provider_auth` | Provider rejected the key (401/403) | Manual (fix the key, reprocess in 3b) |
| `daily_quota_exhausted` | A model's daily request quota (RPD) is used up and no fallback is available (always the case in evaluation mode) | Automatically at the next midnight America/Los_Angeles |
| `model_version_changed` | The API returned a model version different from `GEMINI_*_VERIFIED_VERSION`, or at app start `models.list` showed a `version` different from `GEMINI_*_LISTED_VERSION`, or the model is missing from the list (ADR 0028) | At the next app start after a person checks the change and updates the stored version |
| `model_unavailable` | Circuit breaker: more than half of the last 10 requests to a model ended in HTTP 5xx, after the gateway's own backoff (`MODEL_BREAKER_*` settings) | Automatically after the 10-minute pause; one probe request is sent, and a 5xx on it pauses again |
| `model_version_unverified` | At app start, no `GEMINI_*_LISTED_VERSION` is stored for a model the job needs, or `models.list` could not be read (ADR 0028) | At the next app start once the value is set and the list is readable |
| `ocr_unavailable` | A page has no text layer, route `tesseract` is configured and the Tesseract binary is missing | At the next app start once Tesseract is installed |
| `free_tier_verification_required` | Google requires the project to be verified for free-tier use | Manual: verify the project in AI Studio (never add billing), then reprocess |
| `billing_required` | The provider asks for payment or billing (HTTP 402, or a billing precondition) | Never automatic: billing is never enabled (CLAUDE.md rule 4); report it |

A paused job writes no placeholder fields. Pages already completed are kept and skipped on resume.

Logs are JSON lines on stderr with `request_id` (API) or `job_id` (worker). They never contain document text or secrets.

## Known limitations (measured on the development Mac)

- **PDF parser memory cap on macOS.** `setrlimit(RLIMIT_AS / RLIMIT_DATA / RLIMIT_RSS)` raises `ValueError` on this macOS version, so the OS cannot enforce the cap. The cap is enforced instead by:
  - a watchdog thread in the parser subprocess, which exits when peak RSS exceeds the cap
  - the parent, which polls the child's RSS with `/bin/ps` every 50 ms and kills it

  Single observations on 2026-11-09 with a 256 MB cap:
  - Gradual allocation was stopped by the child watchdog (peak ~228 MB).
  - A single 1.5 GB allocation was killed by the parent watch at an observed RSS of ~311 MB.

  The cap is therefore enforced with a detection delay and can be overshot by a fast allocation. Where `setrlimit` works (e.g. Linux CI), it is also applied. The tests in `backend/tests/test_sandbox_and_probe.py` (marker `slow`) check this behaviour.
- **Tesseract memory cap.** Tesseract runs as a separate process under the same parent-side limits as the parse sandbox: a wall-clock timeout (`TESSERACT_TIMEOUT_SECONDS`) and an RSS cap (`TESSERACT_MEMORY_MB`, default 512) polled with `/bin/ps` every 50 ms.
  - What remains: there is no OS-level limit on macOS (`setrlimit` is refused), and polling means a fast allocation can overshoot the cap before the kill.
  - Unlike the Python parse sandbox, Tesseract has no in-process watchdog.
- **Failed documents cannot be removed individually.** A document that fails upload checks (e.g. `unreadable_pdf`) stays in its shipment. Removing it currently requires deleting the shipment. Spec AC-41 blocks approval while a document is failed, so a per-document delete or dismiss action is needed before Phase 5 (open question).
- **Rate limits are in memory.** They are per process and reset on restart, which is acceptable for a single-user local app.
- **Reviewer identity is not authenticated** (ADR 0023).

## Model version checks (ADR 0028)

- At app start the backend reads `GET /v1beta/models` once (no tokens) and compares each configured model's dated `version` with `GEMINI_*_LISTED_VERSION`. Every call also compares the returned `modelVersion` with `GEMINI_*_VERIFIED_VERSION`.
- The fallback model is used only when both `GEMINI_FALLBACK_VERIFIED_VERSION` and `GEMINI_FALLBACK_LISTED_VERSION` are set. Otherwise a primary daily-quota exhaustion pauses until Pacific midnight.
- **Limitation:** this only detects changes that Google exposes in `models.list`. A change behind the same listed `version` is not detectable (the per-call `modelVersion` echoes the model ID).
