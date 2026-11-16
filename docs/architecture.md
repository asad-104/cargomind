# CargoMind — Architecture

Status: Draft (Phase 1). Describes the planned design; nothing here is implemented yet. Decisions are recorded in `docs/decisions/`.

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
    FS[(file storage<br/>outside served dirs)]
    D --> DB
    A --> FS
  end
  M[(Gemini API, free tier)]
  DS -- live --> R
  DS -- recorded --> REC[static recorded JSON]
  A -- HTTPS, backend only --> M
```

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
  main.py            app factory; lifespan resets stale jobs, starts worker
  config.py          settings from environment only
  logging.py         JSON logs, request_id / job_id, redaction filter
  api/v1/            routes + request/response schemas
  services/          ingestion, processing, review, export, audit, usage
  worker/            queue (atomic claim, stale reset), runner, throttle
  pipeline/          classification, extraction (schemas, prompts, output
                     validation, safe repair), normalization, validation
                     (rule registry, tolerances), reconciliation, exceptions
                     (severity), provenance (excerpt verification), budget
  adapters/          model (Protocol, gemini, mistral (dormant), fake), text (pdf_text,
                     render, tesseract),
                     storage (local), uploads (magic bytes, limits)
  db/                models, session, repositories
eval/                generator, datasets (manifest), baseline, runner,
                     metrics, stats, reports
frontend/src/        tokens/tokens.css, components, features, data
                     (live + recorded DataSource), routes/design (dev only)
```

## 4. Pipeline stages

```mermaid
flowchart LR
  U[Upload] --> V{Upload checks<br/>magic bytes, size,<br/>pages, pixels}
  V -- reject --> X[Rejected + audit]
  V -- ok --> Q[Job queued]
  Q --> T[Text: PDF text layer<br/>or OCR per page]
  T --> C{Rule classifier}
  C -- decided --> E
  C -- inconclusive --> CM[Model classify<br/>max 1 call]
  CM --> E[Model extraction<br/>one page per call,<br/>schema output]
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
| Text extraction | Deterministic (text layer, parsed in a killable subprocess) / adapter (OCR) | ADR 0007 (Proposed), ADR 0016 |
| Classification | Deterministic first, model fallback | ADR 0008 |
| Field extraction | **Model** (bounded) | ADR 0008, 0014 |
| Output validation and safe repair | Deterministic | ADR 0008 |
| Normalization | Deterministic | units, number formats, dates, currency codes |
| Excerpt verification and confidence | Deterministic | ADR 0009 |
| Validation rules (arithmetic, format, within-document only) | Deterministic | ADR 0010 |
| Reconciliation (owns all cross-document checks) | Deterministic | ADR 0011 |
| Exceptions and severity (incl. Low for Needs review and human-conflict proposals) | Deterministic | ADR 0012 |
| Review, approval | Human | ADR 0013 |

## 5. Job lifecycle

```mermaid
stateDiagram-v2
  [*] --> queued: document accepted
  queued --> running: atomic claim (UPDATE … RETURNING)
  running --> succeeded: all pages processed
  running --> failed: unreadable file / non-retryable error
  running --> paused: 429 retries exhausted / budget or quota reached
  paused --> queued: condition cleared (Retry-After elapsed, new month, budget raised)
  running --> queued: app restart (stale reset on startup)
  failed --> queued: user reprocess
  succeeded --> queued: user reprocess
  queued --> cancelled: user cancel (POST /jobs/{id}/cancel) or shipment deleted
  paused --> cancelled: shipment deleted
  succeeded --> [*]
  failed --> [*]
  cancelled --> [*]
```

- One worker and one running job at most (spec AC-12).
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
  subgraph Phase4_7["Evaluation (approved runs only)"]
    EV[eval runner] --> CACHE[(output cache<br/>doc, page, model, prompt version)]
  end
  CACHE --> BUILD[recorded bundle builder<br/>records cache keys + model versions]
  BUILD --> JSON[static recorded JSON]
  JSON --> PAGES[GitHub Pages<br/>Phase 7, after approval]
  PAGES --> UI2[React app, DataSource = recorded]
  UI2 -. no requests .-> X1[/api/v1/]
  UI2 -. no requests .-> X2[Gemini API]
```

- The frontend talks to one `DataSource` interface with two implementations: `live` (HTTP to `/api/v1`) and `recorded` (read-only static JSON).
- In recorded mode every screen shows a "Recorded" label and write actions are disabled (AC-48 to AC-50).
- Recorded data only ever comes from cached real outputs. Nothing is hand-written or synthesized for display.

## 8. Cross-cutting

- **Config:** environment only (`.env`, gitignored; `.env.example` lists names).
- **Logging:** JSON, `request_id` and `job_id`, redaction filter; never document text or secrets.
- **Storage:** UUID filenames under a storage root outside any served directory.
- **Data retention:** local only; a documented command deletes a shipment and its files, and audit events remain.
- **CI:** GitHub Actions pinned by SHA; Docker built only in CI; gitleaks (ADR 0022).
