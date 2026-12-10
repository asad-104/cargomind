# CargoMind — Runbook

How to set up, run, debug, back up, recover and reproduce CargoMind. Every command runs from the repository root.

- **Python** comes only from `uv`, using Homebrew `python3.12` (`UV_PYTHON_DOWNLOADS=never`). The system `python3` (3.9) is never used.
- **Docker** is never run on the development Mac; the image is built only in CI (section 10).
- **Model API calls** happen only in live mode, after an upload, within the configured budget. Any test or evaluation run that calls the API needs approval first (CLAUDE.md rule 3).

Related documents:
- [failure-modes.md](failure-modes.md): what each failure does and the test that proves it.
- [threat-model.md](threat-model.md): threats, mitigations and tests.
- [limitations.md](limitations.md): known limitations.
- [performance.md](performance.md): measured latency, calls and tokens.
- [data-card.md](data-card.md): the datasets.

## 1. Setup

| Task | Command | Notes |
|---|---|---|
| Install everything (locked) | `make setup` | `uv sync --locked` against `backend/uv.lock`, then `npm ci` in `frontend/` |
| Apply migrations | `make migrate` | `alembic upgrade head`; creates `data/cargomind.db` |
| Tesseract (OCR) | `brew install tesseract` (macOS); `apt install tesseract-ocr tesseract-ocr-eng` (Debian, CI, Dockerfile) | Separate process, GPL, not redistributed (ADR 0026). Tests that need it skip with a reason when it is missing. |
| Playwright browsers | `cd frontend && npx playwright install chromium webkit` | Downloads browsers: approval needed on the development Mac (rule 3) |

### Configuration

- **Sources:** configuration comes from the environment or `.env`. Copy `.env.example`; `.env` is gitignored and must never be committed, printed or logged.
- **The model key:** `GEMINI_API_KEY` is the only secret, and it lives only in `.env`. Without it the app runs, and uploads pause with `model_unconfigured`.
- **Paths:** `DATA_DIR=data` and `DATABASE_URL=sqlite:///data/cargomind.db` are relative to the repository root. `data/` is gitignored and not served by anything.
- **Defaults:** every default is in `backend/src/cargomind/config.py`, and none of them is a measurement. They include:
  - **Model calls and budgets:** `MODEL_MAX_RATE_LIMIT_RETRIES` 5, `MODEL_BACKOFF_BASE_SECONDS` 1, `MODEL_BACKOFF_CAP_SECONDS` 60, `BUDGET_CLASSIFICATION_CALLS_PER_DOCUMENT` 1, `BUDGET_ATTEMPTS_PER_PAGE` 3, `BUDGET_HARD_CAP_PER_DOCUMENT` 40.
  - **Validation and reconciliation tolerances:** `VALIDATION_LINE_TOLERANCE` 0.01, `VALIDATION_TOTAL_TOLERANCE_PER_LINE` 0.01, `RECONCILIATION_WEIGHT_RELATIVE_TOLERANCE` 0.005.
  - **Uploads:** `MAX_UPLOAD_BYTES` 20 MB, `MAX_PDF_PAGES` 50, `MAX_IMAGE_PIXELS` 50,000,000, `PDF_PARSE_TIMEOUT_SECONDS` 30, `PDF_PARSE_MEMORY_MB` 512, `PDF_DECOMPRESSION_LIMIT_BYTES` 200 MB.
  - **Worker and logging:** `MIN_TEXT_LAYER_CHARS` 20, `WORKER_ENABLED` true, `WORKER_POLL_SECONDS` 1, `LOG_LEVEL` INFO.
- **Server:** the API binds to `127.0.0.1` by default; there is no authentication (single user, ADR 0023). Never expose it on a shared network.

## 2. Run

| Task | Command |
|---|---|
| API (port 8000) | `make dev` (migrates first; `CARGOMIND_RELOAD=1 make dev` enables auto-reload, which spawns a second process) |
| Frontend (port 5173) | `make frontend-dev`, then open http://127.0.0.1:5173/ (the design gallery is at `/design`, dev only) |
| Recorded demo, no key | `make demo-build && make demo-preview`, then open http://127.0.0.1:4173/cargomind/ |

### Example data without model calls

`backend/scripts/seed_synthetic_examples.py` copies real recorded results for a few DEV bundles into a new, empty scratch directory. By default it uses dev-01, dev-02, dev-08, dev-14 and dev-16, from `eval/runs/dev-pass-3/A`, which exists only locally.
- **Read-only.** It reads the run database through a temporary copy and never reads held-out data. It refuses the app's `data/` directory and any non-empty target.
- **Nothing invented.** It makes no model call and invents no value. Seeded shipments are labelled "Synthetic example".
- **dev-15 (simulated failure).** It is processed by the app's own pipeline from dev pass 3's recorded output. On doc2.pdf page 1 a fake model returns unusable output until the page fails. It is labelled "Simulated failure (fixture)".
- **`--review-fixtures`** adds review states made through the app's services by "Fixture reviewer (seed script)": a corrected destination on dev-08, and a removed approval on dev-01. Playwright uses it.

```bash
PYTHONPATH=backend/src backend/.venv/bin/python backend/scripts/seed_synthetic_examples.py --out /tmp/cargomind-scratch
cd /tmp/cargomind-scratch && env -u GEMINI_API_KEY -u MISTRAL_API_KEY \
  DATABASE_URL=sqlite:////tmp/cargomind-scratch/cargomind.db DATA_DIR=/tmp/cargomind-scratch/data \
  API_PORT=8000 PYTHONPATH=$OLDPWD/backend/src uv run --project $OLDPWD/backend python -m cargomind
```

Then start the frontend. Where to look:
- **Document Inspection.** Open a shipment and a document row.
  - dev-02 has text-layer pages.
  - dev-08 has scanned pages, with evidence boxes from Tesseract word boxes.
  - dev-15 has a failed page.
  - dev-16 has multi-page scans.
  - dev-01 has a three-page document.

## 3. Tests and checks

| Task | Command | What it runs |
|---|---|---|
| Commit gate | `make check` | ruff, mypy, fast backend tests, licence policy, AC coverage freshness, frontend lint, types, unit tests and build, gitleaks (history and working tree). Must pass before every commit. |
| Fast backend tests | `make test` | Excludes `slow` and `integration` |
| Everything but real-API tests | `make test-all` | All backend tests except `integration`; frontend unit tests; Playwright visual, flow and motion suites; built recorded-demo checks |
| Fresh-clone proof | `make clean-clone-check` | Clones HEAD into `/tmp/cargomind-clean-clone-check`, runs `setup check`, deletes the clone |
| Vulnerability audit | `make audit` | pip-audit on the exported locked set (hashes required) and `npm audit`. Sends package names and versions only. Needs the network, so it is not in `check`; CI runs it. |
| Licence report | `make licences` / `make licences-check` | Regenerates or verifies [licences.md](licences.md). Fails on AGPL, GPL, SSPL or unknown licences. |
| AC coverage | `make ac-coverage` / `make ac-coverage-check` | Regenerates or verifies [ac-coverage.md](ac-coverage.md) from the AC citations in tests |
| UI frame timings | `make perf-frames` | Motion checks in Chromium and WebKit, summarised to `docs/performance/ui-frames-<UTC date>.json` |
| Secrets | `make secrets-scan` | gitleaks over the full git history and the working tree, redacted |

- **Integration tests** (`-m integration`) call the real Gemini API. They never run without approval.
- **Browser tests are self-contained.**
  - Playwright starts two throwaway backends with no model key: one empty, one seeded with recorded DEV results.
  - Before every test that uses them, a test-only helper on 127.0.0.1:8797 (`backend/scripts/e2e_reset_server.py`) restores both to the state they had right after seeding.
  - So no test depends on another test's writes or on the order tests run in, and any single spec or test can be run alone.
- **Playwright results** are kept per run and never overwritten:
  - **Folder:** `frontend/playwright-results/run-<UTC stamp>/` holds `results.json`, plus a trace and screenshot for every failed test under `artifacts/`. The folder is gitignored.
  - **Viewing:** open a trace with `npx playwright show-trace <path>/trace.zip`.
  - **Naming a run:** set `CARGOMIND_PW_RUN=<name>`.
  - **In CI:** the folder is uploaded as an artifact when the frontend job fails.

## 4. Debug

- **Service state:**

  ```bash
  curl -s http://127.0.0.1:8000/api/v1/health   # database reachable, worker running, pause state
  curl -s http://127.0.0.1:8000/api/v1/queue    # queued, running and paused jobs, pause_reason, resume_at
  curl -s http://127.0.0.1:8000/api/v1/usage    # calls and tokens per model, budget remaining
  ```

- **Logs** are JSON lines on stderr, with `request_id` (API) or `job_id` (worker). They never contain document text or secrets. To follow one job, filter on its `job_id`.
- **Per-call records:** each model call is stored in the `model_calls` table, with model, returned version, prompt and schema version, tokens, latency and outcome. Per-document records are under Usage in the app.
- **A stuck `running` job** after a crash is reset to `queued` on the next start (`job_reset_on_startup` event). Pages already completed are kept and skipped.
- **A document that failed** shows its reason in the UI and in `GET /api/v1/documents/<id>`. Reprocess it, or delete it (section 6).
- **Pause reasons** shown by `/queue` and `/health`:

| `pause_reason` | Meaning | Resumes |
|---|---|---|
| `model_unconfigured` | `GEMINI_API_KEY`, `GEMINI_PRIMARY_MODEL` or `GEMINI_PRIMARY_VERIFIED_VERSION` is not set | At the next app start once configured |
| `rate_limited` | HTTP 429 persisted after `MODEL_MAX_RATE_LIMIT_RETRIES` | Automatically at `resume_at` |
| `daily_quota_exhausted` | A model's daily request quota (RPD) is used up and no fallback is available (always the case in evaluation mode) | Automatically at the next midnight America/Los_Angeles |
| `budget_exhausted` | The next call would exceed `MODEL_MONTHLY_TOKEN_BUDGET` | Next calendar month (UTC), or at app start if the budget was raised |
| `provider_quota` | The provider reported quota exhaustion | At `Retry-After`, else next month |
| `provider_auth` | The provider rejected the key (401/403) | Manual: fix the key, restart, reprocess |
| `model_unavailable` | Circuit breaker: more than half of the last 10 requests to a model ended in 5xx or a connection error, after backoff | Automatically after 10 minutes; one probe request, and a failure pauses again |
| `model_version_changed` | The returned or listed model version differs from the stored one, or the model is missing from `models.list` (ADR 0028) | At the next app start after a person updates the stored version (section 8) |
| `model_version_unverified` | No `GEMINI_*_LISTED_VERSION` is stored for a needed model, or `models.list` could not be read | At the next app start once set and readable |
| `ocr_unavailable` | Route `tesseract` is configured, a page has no text layer, and Tesseract is missing | At the next app start once Tesseract is installed |
| `database_busy` | The database stayed locked past the busy timeout | Automatically after 30 s |
| `storage_full` | The disk is full (ENOSPC) while writing | Automatically after 10 minutes; free disk space |
| `free_tier_verification_required` | Google requires the project to be verified for free-tier use | Manual: verify in AI Studio (never add billing), then reprocess |
| `billing_required` | The provider asks for payment or billing | Never automatic: billing is never enabled (rule 4); report it |

A paused job writes no placeholder fields. Failure behaviour, row by row, with the tests that prove it, is in [failure-modes.md](failure-modes.md). While the database is locked, the API answers 503 `database_busy` with `Retry-After: 30`. When the disk is full, an upload answers 507 `insufficient_storage` and stores nothing.

## 5. Back up, restore and reset

- **Back up:**
  - `make backup-db` uses SQLite's online backup API, so it is consistent while the app runs. It writes `data/backups/cargomind-<UTC timestamp>.db`.
  - To choose the output path, run `uv run --project backend python -m cargomind.cli backup-db --out <path>` with `PYTHONPATH=backend/src`.
  - Uploaded files live in `data/uploads/`. Copy that folder with the database for a complete backup.
- **Restore:** stop the app, copy the backup over `data/cargomind.db`, and delete any `data/cargomind.db-wal` and `data/cargomind.db-shm`. Restore `data/uploads/` from the same point in time.
- **Reset (destructive):** `make reset-db CONFIRM=yes`.
  - It deletes the database (with its WAL and SHM files), `data/uploads/` and `data/tmp/`, then re-runs migrations.
  - Backups are kept. Without `CONFIRM=yes` it refuses (exit 2).
  - This is the only operation that removes audit events.

## 6. Data retention, review, reprocess and export

- **Delete a shipment:** `curl -X DELETE http://127.0.0.1:8000/api/v1/shipments/<id>` removes the shipment, its documents, jobs and stored files. Audit events are kept (AC-43). Returns 409 while one of its documents is processing.
- **Delete a failed document** (only `failed` or `rejected`; a reviewer and reason are required):

  ```bash
  curl -X DELETE http://127.0.0.1:8000/api/v1/documents/<id> \
    -H 'Content-Type: application/json' -d '{"reviewer": "Name", "reason": "unreadable scan"}'
  ```

- **Reprocess a document:** reuses stored page text. Add `"force_ocr": true` to repeat OCR.

  ```bash
  curl -X POST http://127.0.0.1:8000/api/v1/documents/<id>/reprocess \
    -H 'Content-Type: application/json' -d '{"reviewer": "Name"}'
  ```

  A cached response is reused when every cache-key part matches (AC-79), so reprocessing an unchanged document uses no quota.
- **Export:** `GET /api/v1/shipments/<id>/export?format=json|csv`.
  - An export is never an approval: check `approval.approved` and the exception list.
  - The JSON Schema in `docs/schemas/export-v1.schema.json` is generated from the export models. Regenerate it with `PYTHONPATH=backend/src uv run --project backend python -m cargomind.cli export-schema`; a test fails when it is stale.

## 7. Quota exhaustion recovery

Limits are per model, per project, on the free tier, as recorded in CLAUDE.md on 2026-11-13. They are configuration (`GEMINI_*_RPM`, `_TPM`, `_RPD`), not code.

1. **Per-minute limit (429):** the gateway backs off exponentially and resumes by itself. Nothing to do. If `rate_limited` persists, lower `GEMINI_PRIMARY_RPM` to slow the throttle.
2. **Daily quota (`daily_quota_exhausted`):**
   - The job waits until midnight America/Los_Angeles and resumes on its own; completed pages are kept.
   - The app falls back to the fallback model only if both `GEMINI_FALLBACK_VERIFIED_VERSION` and `GEMINI_FALLBACK_LISTED_VERSION` are set. The fallback has not been verified live, so it is disabled by default.
   - The evaluation runner never falls back.
3. **Monthly token budget (`budget_exhausted`):**
   - Check `GET /api/v1/usage`.
   - Either wait for the next UTC month, or raise `MODEL_MONTHLY_TOKEN_BUDGET` deliberately and restart. Raising it is a decision, not a fix.
4. **Never** add billing or a payment method to get more quota (rule 4). `billing_required` is reported, never worked around.

## 8. Model version change procedure

Detection follows ADR 0028:
- **At start:** the app reads `GET /v1beta/models` once (no tokens) and compares each configured model's dated `version` with `GEMINI_*_LISTED_VERSION`.
- **On every call:** it compares the returned `modelVersion` with `GEMINI_*_VERIFIED_VERSION`.
- **Result:** a mismatch pauses jobs with `model_version_changed`. A missing value or an unreadable list pauses them with `model_version_unverified`.

When this happens:
1. Do not edit the stored version just to clear the pause.
2. Confirm the change. Read the listed version in the pause detail or the `model_version_changed` log event, and check Google's release notes for that model.
3. Decide whether the new version is acceptable. A version change means new outputs are not comparable with recorded evaluation results, and the recorded demo and reports keep naming the version they used.
4. If it is acceptable, re-verify. A short live check on synthetic pages is a model call and needs approval (rule 3).
5. Update `GEMINI_*_VERIFIED_VERSION` and `GEMINI_*_LISTED_VERSION` in `.env` yourself (never paste the file anywhere), then restart. Paused jobs resume.
6. Record the change and the date in an ADR or the evaluation run log, if it affects evaluation.

Limitation: only changes that Google exposes in `models.list` are detectable. The per-call `modelVersion` echoes the model ID.

## 9. Recorded demo: build and deploy

The recorded demo is a static, read-only snapshot of real recorded runs (ADR 0042; AC-48 to AC-50). It is live at https://asad-104.github.io/cargomind/. Deploying needs approval.

| Step | Command | Notes |
|---|---|---|
| Re-export the snapshot | `make demo-export` | Reads `eval/runs/dev-pass-3` and `eval/runs/heldout-1` (local only) through the app's read endpoints. Rewrites `frontend/recorded/`. No network, no model. Unchanged inputs give byte-identical output. |
| Build | `make demo-build` | Static site in `frontend/dist-recorded/` (base `DEMO_BASE`, default `/cargomind/`). Works from a clean clone, because the snapshot is committed. |
| Preview | `make demo-preview` | http://127.0.0.1:4173/cargomind/ |
| Test | `make demo-test` | Builds, then checks with Playwright: no request to `/api` or any model, "Recorded" labels, disabled writes, no layout shift, both themes |

- **Bundles shown:** dev-02 and dev-08 (DEV), and ho-04, ho-09, ho-11 and ho-20 (held-out, from the single run).
- **Other bundles:** adding any needs a decision first. Held-out data is never re-run to produce them.

### Deploying the demo

**The way to redeploy** is the `pages` workflow (`.github/workflows/pages.yml`). It builds the demo from the committed source, so what is served always matches a commit.
- **Trigger:** manual only (Actions → pages → Run workflow). It never runs on push or on pull requests.
- **Build job** (read-only token): `npm ci`, `npm run build:recorded` with `DEMO_BASE=/cargomind/`, a check that no source map (`*.map`) is in the output, then the Pages artifact upload.
- **Deploy job:** the only job with `pages: write` and `id-token: write`. It runs no project code: it checks nothing out and only calls `actions/deploy-pages`.
- **Pinning:** every action is pinned by commit SHA; `backend/tests/test_ci_supply_chain.py` enforces the trigger, the permissions and the deploy job's shape.

**One-time settings change** (repository owner, before the first run):
1. Settings → Pages → Build and deployment → Source: **GitHub Actions** (it is "Deploy from a branch", `gh-pages`, until then).
2. Settings → Environments → `github-pages` → Deployment branches and tags: add `main`. The current rule allows only `gh-pages`, so a run from `main` would be refused.

**Before switching**, the site is the `gh-pages` branch: one commit, "Recorded no-key demo, built from ae409ef" (see [pre-publish-audit.md](pre-publish-audit.md)). After the switch that branch is no longer served; delete it only after the first workflow deploy is checked.

## 10. CI and the Docker image

- **Workflow:** `.github/workflows/ci.yml`, on every push and pull request. Pushing needs approval.
- **Jobs:**
  - backend: lint, types, tests, licence policy;
  - frontend: lint, types, unit tests, build, motion checks, with the Playwright results uploaded on failure;
  - audit: pip-audit and npm audit;
  - secrets: gitleaks 8.30.1 over full history, with a checksum-verified binary;
  - docker: build and smoke test.
- **Hardening:**
  - every action is pinned by commit SHA, with a version comment;
  - the top-level permission is `contents: read`;
  - credentials are not persisted, there is no `pull_request_target`, and no secrets are used;
  - `backend/tests/test_ci_supply_chain.py` enforces all of this.
- **The Docker image:**
  - The `Dockerfile` builds a non-root (uid 10001) backend image with Tesseract, with base images pinned by digest.
  - CI builds it and smoke-tests health, the database, the worker, Tesseract, upload rejection and that API docs are off.
  - It is **never pushed or published**, because Tesseract (GPL) would then be redistributed (ADR 0026). Never run it on the development Mac (rule 7).

## 11. Evaluation reproduction

All commands are run from the repository root with `PYTHONPATH=backend/src:.` and `backend/.venv/bin/python`.

| Step | Command | Model calls |
|---|---|---|
| Regenerate the dataset into a scratch folder and compare with the manifest | `-m eval.generator.build --out <scratch dir> --seed 20261117`, then compare file SHA-256s with `eval/datasets/manifest.json` | None |
| Oracle check (truth → F1 = 1.0) | `-m eval.oracle --split dev` | None |
| Estimate a run | `-m eval.runner --estimate` | None (prints calls, tokens and minimum days) |
| End-to-end smoke with the fake model | `-m eval.runner --offline-smoke --bundles dev-02,dev-08` | None |
| Score a recorded dev run | `-m eval.report --run-id dev-pass-3 --out <file>` | None; reads the local `eval/runs/dev-pass-3` |
| A new live dev run | `-m eval.runner --live-dev --run-id <id> --cap-primary-requests N --cap-primary-tokens T ...` | **Yes**; needs approval with the call count, tokens, model and time stated first |
| The held-out run | — | **Never re-run.** It was run once, on 2026-11-30. |

- **Regenerating the dataset:** only a generator at the commit recorded in the manifest (`a727796`) is expected to reproduce it byte for byte. Never regenerate into `eval/datasets/` itself.
- **Re-scoring the held-out run** (only if a scorer bug is found, pre-registration §16 item 8):
  - check out the frozen files from tag `prereg-freeze-v1.1`;
  - read the local `eval/runs/heldout-1` cache;
  - pass the full manifest hash with the unlock flag;
  - report both results and log the deviation.
  - The tags are never moved and the tagged files never change (rule 14).
- **The arm B diagnostic:** `eval/diagnostics/heldout_b_counts.py` reproduces every figure in [evaluation/heldout-b-diagnostic.md](evaluation/heldout-b-diagnostic.md), counts only.
- **Committed results:** they live in `docs/evaluation/` (`dev-pass-*.json`, `heldout-1.json`, reports). The run workspaces and caches in `eval/runs/` are local and not committed, so a fresh clone can rebuild the demo but cannot re-score.

## 12. OCR route

Pages without a text layer are rendered with pypdfium2.
- **Default (`PAGE_IMAGE_ROUTE=image`, ADR 0027):** the page image goes to the model, and Tesseract text is used only to verify excerpts. Values that Tesseract cannot confirm stay uncertain.
- **Alternative (`PAGE_IMAGE_ROUTE=tesseract`):** the OCR text is sent instead.
- **Tesseract limits:** it runs as a separate process, with a wall-clock timeout (`TESSERACT_TIMEOUT_SECONDS`) and an RSS cap (`TESSERACT_MEMORY_MB`, default 512) polled every 50 ms.
