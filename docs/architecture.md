# CargoMind — Architecture

Status: describes the system as built, at the end of Phase 6 (2026-12-09). Decisions are recorded in `docs/decisions/` (ADR 0001 to 0042). Related: [runbook.md](runbook.md), [threat-model.md](threat-model.md), [failure-modes.md](failure-modes.md), [limitations.md](limitations.md).

## 1. Shape

A modular monolith: one FastAPI process that serves the versioned REST API and runs one in-process background worker, a SQLite database, local file storage, and a React + TypeScript + Vite frontend. The only external service is the Google Gemini API free tier, called from the backend through the provider adapter (ADR 0026); Tesseract runs locally as a separate process.

```mermaid
flowchart LR
  subgraph Browser
    UI[React app]
    DS{DataSource}
    UI --> DS
  end
  subgraph Mac["Local machine"]
    subgraph API["FastAPI process"]
      R[api /api/v1] --> S[services]
      W[worker] --> S
      S --> P[pipeline<br/>pure logic]
      S --> A[adapters]
      S --> D[db]
    end
    DB[(SQLite, WAL)]
    LED[(usage ledger<br/>separate SQLite file)]
    FS[(file storage<br/>outside served dirs)]
    TES[Tesseract<br/>separate process]
    D --> DB
    S --> LED
    A --> FS
    A --> TES
  end
  M[(Gemini API, free tier)]
  DS -- live --> R
  DS -- recorded --> REC[static recorded JSON<br/>frontend/recorded]
  A -- HTTPS, backend only --> M
```

- The **usage ledger** is shared by the app and every evaluation run (ADR 0041), so per-model RPM, TPM and RPD limits and the monthly token budget are counted across both.
- **Tesseract** and the **PDF parser** run as separate, killable processes with time and memory caps (ADR 0016, 0027).

## 2. Layers and the dependency rule

```mermaid
flowchart TD
  api --> services
  services --> pipeline
  services --> adapters
  services --> db
  worker --> services
  adapters -.implements.-> ports[pipeline ports / Protocols]
```

| Layer | May import | Must not import |
|---|---|---|
| `api` | `services`, its own schemas | `adapters`, `db` models directly, `pipeline` internals |
| `services` | `pipeline`, `adapters`, `db` | `api` |
| `worker` | `services` | `api` |
| `pipeline` | standard library, Pydantic | `adapters`, `db`, `httpx`, file or network I/O, the model client |
| `adapters` | third-party clients, `pipeline` types | `api`, `services` |
| `db` | SQLAlchemy | `api`, `services`, `adapters` |

The `pipeline` rule is enforced by an import test (spec AC-31). Model access reaches the pipeline only as data already returned by a service.

## 3. Module map

```
backend/src/cargomind/
  main.py            app factory; lifespan: model version check, stale-job reset, worker
  config.py          settings from environment only
  logging_config.py  JSON logs, request_id / job_id, redaction filter
  cli.py             backup-db, reset-db, export-schema
  api/               errors (incl. 503 database_busy, 507 insufficient_storage),
                     middleware (request IDs, late resource errors), deps
  api/v1/            routes, schemas, streamed uploads
  services/          ingestion, processing, review, triage, export, audit, shipments,
                     jobs + queue (atomic claim, stale reset), model_gateway (cache,
                     budget, ledger reservation, pacing, version check), ratelimit,
                     quota, circuit_breaker, usage_ledger, model_versions,
                     inspection (+ server-rendered pages and thumbnails), reads,
                     worklists, summaries, resource_errors
  worker/            runner (one job at a time, pause/resume), handlers
  pipeline/          classification, schemas, prompts, output (validation, safe repair),
                     normalization, validation (rules, tolerances), reconciliation,
                     exceptions (severity), provenance (excerpt verification),
                     containers (ISO 6346), budget, view
  adapters/          model (Protocol, gemini, mistral (dormant), fake), text (pdf_text,
                     render, tesseract), storage (local), uploads (sniff, pdf_probe,
                     sandbox, images)
  db/                models, enums, session, types
backend/migrations/  Alembic migrations
backend/scripts/     seed_synthetic_examples, export_recorded_demo, licence_report,
                     ac_coverage
eval/                generator, datasets (manifest), baseline, arms, runner, live,
                     guard, metrics, stats, report, diagnostics
frontend/src/        tokens, theme, styles, motion, components, design (gallery, dev only),
                     api (live client and queries), recorded (recorded data source,
                     labels), app (home, shipments, inspection, review, worklists, settings)
```

## 4. Pipeline stages

```mermaid
flowchart LR
  U[Upload] --> V{Upload checks<br/>magic bytes, size,<br/>pages, pixels}
  V -- reject --> X[Rejected + audit]
  V -- ok --> Q[Job queued]
  Q --> T{Page has a<br/>text layer?}
  T -- yes --> TL[Page text]
  T -- no --> IMG[Page image<br/>+ Tesseract text<br/>for verification only]
  TL --> C{Rule classifier}
  IMG --> C
  C -- decided --> E
  C -- inconclusive --> CM[Model classify<br/>max 1 call]
  CM --> E[Model extraction<br/>one page per call,<br/>schema output,<br/>via model gateway]
  E --> OV{Schema valid?}
  OV -- no, retries left --> E
  OV -- no, budget spent --> F[Page extraction_failed<br/>escalate to human]
  OV -- yes --> N[Normalize]
  N --> PV[Excerpt verification]
  PV --> VA[Deterministic validation]
  VA --> RC[Reconciliation<br/>across shipment docs]
  RC --> EX[Exceptions]
  EX --> HR[Human review]
  HR --> AU[Audit trail]
  HR --> OUT[Export JSON / CSV]
```

| Stage | Kind | Notes |
|---|---|---|
| Upload checks | Deterministic | ADR 0016 |
| Text extraction | Deterministic (text layer, parsed in a killable subprocess). Pages without one go to the model as images; Tesseract text only verifies excerpts | ADR 0016, 0026, 0027 (ADR 0007 superseded) |
| Classification | Deterministic first, model fallback | ADR 0008 |
| Field extraction | **Model** (bounded) | ADR 0008, 0014 |
| Output validation and safe repair | Deterministic | ADR 0008 |
| Normalization | Deterministic | units, number formats, dates, currency codes |
| Excerpt verification and confidence | Deterministic | ADR 0009 |
| Validation rules (arithmetic, format, within-document only) | Deterministic | ADR 0010 |
| Reconciliation (owns all cross-document checks) | Deterministic | ADR 0011 |
| Exceptions and severity (incl. Low for Needs review and human-conflict proposals) | Deterministic | ADR 0012 |
| Review, approval | Human | ADR 0013 |

## 4a. Model gateway

Every model call goes through `services/model_gateway.py` (ADR 0006, 0024, 0026, 0035, 0041).

```mermaid
flowchart TD
  REQ[Page extraction or classification request] --> CA{Response cache hit?<br/>doc hash, page, model, version,<br/>prompt, schema, settings}
  CA -- yes --> HIT[Return cached response<br/>record cache_hit, no quota used]
  CA -- no --> BU{Monthly token budget left?}
  BU -- no --> P1[Pause: budget_exhausted]
  BU -- yes --> BR{Circuit breaker closed?}
  BR -- open --> P3[Pause: model_unavailable]
  BR -- closed --> LR{Reserve RPM / TPM / RPD<br/>in the shared ledger}
  LR -- daily quota used --> P2[Pause: daily_quota_exhausted<br/>or fallback model if verified]
  LR -- ok --> AD[Adapter: HTTPS generateContent<br/>backoff on 429 and 5xx]
  AD --> REC[ModelCall row + ledger row<br/>tokens, latency, status; never text]
  REC --> VC{Returned version<br/>= verified version?}
  VC -- no --> P4[Pause: model_version_changed]
  VC -- yes --> OUT[Schema validation, safe repair,<br/>bounded retries]
```

At app start, `models.list` is read once and each model's listed version is compared with the stored one (ADR 0028). A paused job writes no placeholder values; its completed pages are kept.

## 5. Job lifecycle

```mermaid
stateDiagram-v2
  [*] --> queued: document accepted
  queued --> running: atomic claim (UPDATE … RETURNING)
  running --> succeeded: all pages processed
  running --> failed: unreadable file / non-retryable error
  running --> paused: quota, budget, rate limit, model version,<br/>breaker open, database busy, disk full
  paused --> queued: resume_at reached, or condition cleared at app start
  running --> queued: app restart (stale reset on startup)
  queued --> cancelled: user cancel (POST /jobs/{id}/cancel) or shipment deleted
  paused --> cancelled: shipment deleted
  succeeded --> [*]
  failed --> [*]
  cancelled --> [*]
```

- One worker and one running job at most (spec AC-12).
- Reprocessing a document creates a new queued job; finished jobs are never reopened. A shipment with a running job cannot be deleted (409).
- Pause reasons and how each resumes are listed in [runbook.md](runbook.md) section 4, and each failure path is tested in [failure-modes.md](failure-modes.md).
- Claims are atomic. SQLite 3.54.1 is available locally, so `UPDATE … RETURNING` (≥ 3.35) is supported (ADR 0004).
- Work is idempotent per (document, pipeline version). Human-confirmed fields are never overwritten (AC-40).

## 6. Agentic vs deterministic map and call budgets

The only agentic part is model use inside extraction and fallback classification. It works within fixed budgets and cannot act outside them (ADR 0014).

| Budget | Default | On exhaustion |
|---|---|---|
| Classification calls per document | 1 (only if rules are inconclusive) | doc type `other/unknown`, Needs review |
| Extraction attempts per page | 1 + 2 retries = 3 | page `extraction_failed`, escalated to human |
| Model calls per document | 3 × pages + 1, hard cap 40 | remaining pages `extraction_failed`, escalated |
| Request timeout | `MODEL_TIMEOUT_SECONDS` (60 s) | counts as a failed attempt |
| 429 retries per request | 5 (exponential backoff, cap 60 s) | job `paused` |
| Monthly tokens | `MODEL_MONTHLY_TOKEN_BUDGET` | all model work `paused` |

These defaults are design choices, not measured values.

The model **cannot**: invent values (unverifiable excerpts are marked `uncertain`), execute code, read or modify files, call tools, change any status, approve or dismiss discrepancies, make external transactions, or loop (every loop is bounded by the budgets above).

## 7. Recorded-mode data flow

```mermaid
flowchart LR
  subgraph Eval["Evaluation runs (approved, local)"]
    EV[eval runner] --> RUNDB[(run databases + response cache<br/>eval/runs, not committed)]
  end
  RUNDB --> EXP[export_recorded_demo.py<br/>reads via the app's GET endpoints;<br/>records cache keys, model versions, hashes]
  EXP --> JSON[static snapshot<br/>frontend/recorded, committed]
  JSON --> BUILD[make demo-build<br/>frontend/dist-recorded]
  BUILD --> PAGES[GitHub Pages<br/>only after approval]
  PAGES --> UI2[React app, recorded data source]
  UI2 -. no requests .-> X1[api/v1]
  UI2 -. no requests .-> X2[Gemini API]
```

- The frontend talks to one `DataSource` interface with two implementations: `live` (HTTP to `/api/v1`) and `recorded` (read-only static JSON).
- In recorded mode every screen shows a "Recorded" label and write actions are disabled (AC-48 to AC-50, ADR 0042).
- The snapshot holds DEV bundles dev-02 and dev-08 and held-out bundles ho-04, ho-09, ho-11 and ho-20 from the single held-out run. It has not been deployed.
- Recorded data only ever comes from cached real outputs. Nothing is hand-written or synthesized for display.

## 8. Cross-cutting

- **Config:** environment only (`.env`, gitignored; `.env.example` lists names).
- **Logging:** JSON, `request_id` and `job_id`, redaction filter; never document text or secrets.
- **Storage:** UUID filenames under a storage root outside any served directory.
- **Data retention:** local only; a documented command deletes a shipment and its files, and audit events remain.
- **Resource errors:** a locked database or a full disk pauses the worker (`database_busy`, `storage_full`) and makes the API answer 503 or 507; nothing is half-stored.
- **CI:** GitHub Actions pinned by SHA, `contents: read` only. Jobs: backend, frontend, audit (pip-audit, npm audit), secrets (gitleaks), docker (build and smoke test, never pushed) (ADR 0022). CI runs on every push and pull request; run #27 (`ae409ef`) was the first with all of these jobs, and all passed.
- **Container:** the `Dockerfile` builds a non-root backend image with Tesseract, base images pinned by digest. It is built only in CI and never published (Tesseract GPL redistribution, ADR 0026).
