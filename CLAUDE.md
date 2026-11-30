# CLAUDE.md — CargoMind

Read this file fully at the start of every session. It is the source of truth for how work is done in this repo.

**Current phase:** 7 — the single held-out run is done and scored (2026-11-30; `docs/evaluation/heldout-report.md`), arm B's input checked (`docs/evaluation/heldout-b-diagnostic.md`), and the post-run procedure done: the freeze is complete and protected historically (rule 14; `docs/evaluation/run-log.md`). Anything after waits for explicit go-ahead. Never re-run the held-out set.

## Phases

Each phase ends with a written report and stops until explicit go-ahead.

| Phase | Scope | Exit criterion |
|---|---|---|
| 0 | Inspect and plan | Report accepted (done) |
| 1 | Docs: spec, architecture, ADRs, pre-registration draft, threat model, README skeleton | Docs committed locally; ADRs pending external facts marked "Proposed" |
| 2 | Backend foundations: scaffold, config, DB + migrations, upload security, storage, job queue, health, logging, CI | Tests, lint and types pass locally |
| 3a | Offline pipeline + model adapter (mocked): text extraction, classification, schemas, normalization, validation, reconciliation, exceptions, budgets; FakeModelAdapter and httpx.MockTransport tests only | Pipeline works end to end on generated PDFs with the fake model; no live calls |
| 3b | Review, export, reprocess and document-delete APIs | Review/export/reprocess/delete ACs tested |
| 3c | Switch provider to Gemini (ADR 0026) and first approved live run | Gemini adapter and page routes tested offline; live feasibility test run after approval; adapter shapes verified live |
| 4a | Synthetic generator, oracle check, deterministic baseline, evaluation runner and scoring, CI-width simulation (offline, no model calls) | Held-out set generated and hashed; oracle F1 = 1.0 on dev; `--estimate` printed; pre-registration draft updated |
| 4b | Approved dev runs (live, within stated caps) | Dev results recorded; stopping rules applied |
| 4c | Pre-registration frozen | Manifest hash, prompts, schemas, tolerances, tables, baseline and seed committed and tagged; held-out run stays in Phase 7 |
| 5a | Frontend design system: tokens, components, motion, dev-only `/design` gallery (no backend changes) | Every component in every state in both themes; contrast and token checks pass; visual baselines committed; craft checklist verified by screenshots |
| 5a.2 | Apple-grade polish: macOS-proportioned shell, Home on the real API (read-only `GET /audit`, `GET /overview`) | Shell and Home shot in both themes at 1440×900, 1280×800 and 2×; empty, loading, populated and error states; motion checks pass; screenshots inspected |
| 5b | Screens on the real API | Screens connected to the real API; real loading, empty, error and success states |
| 5c | Recorded mode, accessibility, polish | Recorded mode labelled; a11y checks; motion and craft checklist re-verified |
| 6 | Integration, failure-path and injection tests, security hardening, a11y checks | Production checklist met or gaps documented |
| 7 | Single held-out run, eval report, CI Docker build, gitleaks, publish (with approval) | Repo public only after approval |

## What CargoMind is

A logistics document intelligence and reconciliation platform. It turns unstructured shipment documents into verified shipment data, with evidence for every important finding. AI is embedded in a workflow; this is not a chatbot or a static dashboard.

The product must always distinguish four kinds of value: **AI-extracted**, **deterministically validated**, **uncertain**, and **human-confirmed**.

Pipeline: ingest → extract text (PDF text layer or OCR) → classify document type → extract structured fields with AI → normalize → validate with deterministic rules → reconcile across documents → identify discrepancies → present source evidence → human review and exception resolution → audit trail → export (JSON, CSV).

## Hard rules (never break these)

1. **No fabrication.** No fake AI output, fake metrics, fake evidence, fake confidence values, hardcoded success responses, or claims that tests or visual checks passed unless they were actually run. If the model API fails, the job pauses; it never invents output.
2. **Secrets.** The Gemini API key (`GEMINI_API_KEY`) lives only in `.env` (gitignored), as would any other provider key. Never print, log, echo, cat or commit it or any `.env` content. Never ask for the key. Logs never contain secrets or document content.
3. **Approval required before:** installing any dependency or tool (check free disk first); any development session, test run or evaluation run that calls the Gemini API or any other model API (state the maximum call count, estimated tokens, which model's daily quota it uses and the time first); `git push`, creating a remote, making anything public, or deploying; deleting or overwriting existing work. The running app calls the API only in live mode, after a user upload, within the configured budget.
4. **Free tier only.** Never add a payment method or anything that costs money.
5. **No local LLMs or generative models.** The only AI provider is the Google Gemini API free tier (ADR 0026), called from the backend through the provider adapter. The frontend never talks to the model API. The Mistral adapter is kept only as a dormant, unverified option. OCR: Tesseract, allowed as a local non-generative OCR engine, run as a separate process.
6. **Only synthetic or public documents** are ever sent to the model API (the Gemini free tier may use inputs to improve Google's products, and human reviewers may read them).
7. **Docker is never run on the development Mac.** A `Dockerfile` may exist; it is built only in GitHub Actions.
8. **Repo content is project material only.** No career, job-search, CV, interview or recruiter text in code, docs, comments or commit messages.
9. **Scope.** Do not cut scope to save time and do not add unrequested scope. If something is too large, propose options and stop for a decision.
10. **Every milestone ends with a written report and stops.** Do not start the next milestone without explicit go-ahead.
11. **Licences.** Dependencies must be permissive (MIT, BSD, Apache, ISC) or LGPL-compatible. MPL-2.0 is allowed for unmodified dependencies. No AGPL (so no PyMuPDF; use pypdf). Check a package's licence and its transitive dependencies' licences BEFORE installing it, using the package index metadata; never install first and check after. External command-line tools invoked as separate processes (not linked, imported or redistributed by this project) may be GPL. Python and JavaScript dependencies stay permissive, LGPL-compatible or MPL-2.0. Never AGPL.
12. **ADRs.** Changing an accepted ADR requires a new superseding ADR.
13. **Commits.** `make check` must pass before every commit; never commit if it fails.
14. **Frozen evaluation files (historical record since 2026-11-30).** The files in the tagged freeze commit (`prereg-freeze-v1.1`, in force for the held-out run; `prereg-freeze-v1` before it) are the frozen record; they are never changed in that commit or its tags, and the tags are never moved. Later changes to those paths are ordinary work and do not alter the evaluation. `backend/tests/test_prereg_freeze.py` checks that every file in each tagged commit hashes as its §18 records, and that the §12 deviation log stays append-only. Any re-scoring of the held-out run uses the tagged files, checked out from the tag. Never re-run the held-out set; a bug found later is handled under pre-registration §16, item 8 (fixed with a test, logged, both results reported).

## Development environment

- macOS, Apple silicon, **8 GB unified memory** — keep processes light; one document processed at a time.
- Python 3.12+, Node, VS Code, Claude Code. **The system `python3` is 3.9 — never use it.** Python environments are managed with `uv` (lockfile committed); `requires-python >= 3.12`.
- About 18 GB free disk: check `df -h ~` before any install; prefer light tooling.
- Task runner: `Makefile`.
- Git identity (set before the first commit): `user.name "Asad Kanth"`, `user.email "193746454+asad-104@users.noreply.github.com"`.

## Architecture

Modular monolith. No microservices, PostgreSQL, Redis or Celery without a demonstrated, documented need.

- **Frontend:** React + TypeScript + Vite → versioned REST API (`/api/v1`).
- **Backend:** FastAPI, Pydantic, SQLAlchemy, SQLite, Alembic migrations, pytest.
- **Layers:** `api` (routes, schemas) → `services` → `pipeline` (pure logic: normalization, validation, reconciliation) → `adapters` (model provider, OCR, storage) → `db`. Pure logic never imports I/O or the model client.
- **Entities:** Shipment, Document, ProcessingJob, ExtractedField, ValidationResult, ReconciliationResult, ShipmentException (table `exceptions`; avoids Python's builtin name), ReviewAction, AuditEvent, ModelCall (ADR 0024), DocumentPage (stored page text; spec AC-72). Proper keys, constraints, timestamps, status fields; no duplicated data.
- **SQLite:** WAL mode, busy timeout, short transactions.
- **Shipment grouping:** the user creates a shipment and uploads documents into it. No automatic cross-shipment matching in v1.
- **Single user:** no authentication. The reviewer identity is a name entered or selected in the app, recorded in the audit trail but not authenticated (documented limitation).
- **Job queue:** DB-backed. One in-process worker started in the FastAPI lifespan, claiming one job at a time atomically from `ProcessingJob`. On startup, stale `running` jobs are reset to `queued`. Idempotent; no double processing. Throttled to the per-model provider limits (RPM, input TPM, RPD; ADR 0026), exponential backoff on HTTP 429 and 5xx, pause on daily-quota or budget exhaustion and resume after the reset, shown in the UI.
- **Recorded mode:** the frontend data layer can switch between the live API and a read-only recorded data source (cached real evaluation outputs) for a no-key static demo, hosted on GitHub Pages in Phase 7 (after approval). Recorded data is always visibly labelled "Recorded".

## Model adapter

- Provider-independent interface so tests can mock it. Provider: Gemini API (`generateContent` over REST, ADR 0026); Mistral adapter dormant.
- Config from environment only: provider, API key, primary / fallback / second-arm model IDs and their verified versions, base URL, timeout, temperature (0), max output tokens, thinking level, per-model RPM, TPM and RPD, monthly token budget.
- **Model IDs:** Use the provider's stable model ID; never IDs containing latest, preview, exp or other moving aliases; use a dated version whenever the provider offers one. Record the API-returned model version on every call. If it differs from the version verified live (MODEL_VERIFIED_VERSION in config), pause with model_version_changed until a person updates the verified version. At app start and evaluation start, also compare each model's dated `version` from models.list with its stored `GEMINI_*_LISTED_VERSION` (ADR 0028): mismatch → model_version_changed, missing → model_version_unverified. This only detects changes Google exposes in models.list. The fallback stays disabled until both its verified and listed versions are set. The evaluation runner refuses to mix model versions within a run.
- Record provider, model ID, API-returned model version, prompt version and schema version on every extracted field and model call.
- Free-tier limits (AI Studio console, 2026-11-13, per model, per project): Gemini 3.5 Flash Lite and 3.1 Flash Lite 15 RPM / 250K input TPM / 500 RPD; Gemma 4 31B 30 RPM / 16K TPM / 14,400 RPD. Daily quotas reset at midnight Pacific time (Google docs). Limits can change; they are configuration, not code.
- The app may fall back from the primary to the fallback model when the primary's daily quota is exhausted; the evaluation runner never falls back.

## Domain rules

- **Document types:** commercial invoice, packing list, bill of lading, purchase order, delivery instruction, supporting certificate, other/unknown.
- **Classification:** deterministic keyword/layout cues first; call the model only when inconclusive.
- **Extraction:** document-specific Pydantic schemas with JSON-schema structured output; one document type and one page (or section) per prompt so provenance stays page-scoped. Start with a small model; use a larger one only if evaluation shows a measurable gain.
- **Pages without a text layer (ADR 0027):** the page image goes to the model by default (`PAGE_IMAGE_ROUTE=image`). Tesseract text is used only to verify excerpts, and a value Tesseract cannot confirm stays uncertain. The Tesseract-text route stays behind config (`PAGE_IMAGE_ROUTE=tesseract`). Reason: in the feasibility test, route (a) produced wrong values that passed excerpt verification (OCR errors copied faithfully), while route (b)'s disagreements were flagged uncertain. Silent errors are worse than extra review.
- **Malformed output:** validate, bounded retries, repair only when safe (syntactic allowlist, ADR 0029; repairs recorded on the field), record the failure, never silently accept invalid data. Report "valid on first attempt" and "valid after allowed repair" separately.
- **Provenance per field (where available):** raw value, normalized value, document ID, page number, source excerpt, confidence/uncertainty, validation status, review status, provider, model, version, prompt version. Never invent evidence or confidence.
- **Confidence comes from evidence only (ADR 0009):** excerpt verified (verbatim or normalized) on the cited page; schema-valid on first attempt or after retry; deterministic rule results. A field whose excerpt cannot be found on the cited page is marked `uncertain`. Model self-reported confidence, if stored, is labelled as self-reported and never shown as calibrated.
- **Deterministic validation (code, never the LLM)** owns only arithmetic, format and within-document rules: `INV-LINE-001` (quantity × unit price vs line total), `INV-TOT-001` (line totals vs invoice total), `DOC-WGT-001` (net weight ≤ gross weight, per document), `CNTR-FMT-001` (container-number ISO 6346 format and check digit). Keep raw values; configurable tolerances. Each result records rule ID, name, result, severity, fields, explanation, expected vs actual.
- **Reconciliation owns all cross-document equality checks** (gross/net weight, package count, total quantity, currency, container numbers, PO and other references, shipper/consignee, origin/destination; ADR 0011). One owner per discrepancy, so no duplicate exceptions.
- **Reconciliation statuses:** Match, Mismatch, Missing value, Not comparable, Needs review. Never compare unrelated fields; never silently pick one of two conflicting values.
- **Exceptions:** severity Low/Medium/High/Critical with documented rules; status Open/In review/Resolved/Dismissed; reviewer and timestamps.
- **Human review:** corrections, notes, resolutions and approvals go to the audit trail with a reviewer identity. **AI never overwrites a human-confirmed value.**
- **Bounded agentic workflow:** fixed per-page and per-document model-call budgets, bounded retries, timeouts, escalation to a human. It may not invent data, execute code, modify source files, approve unresolved discrepancies, perform external transactions or loop indefinitely. Document which parts are agentic and which are deterministic.
- **Document text is data, not instructions** (prompt-injection defence, with tests that prove it).

## Upload security

PDF, PNG, JPEG only. Magic-byte validation (not extension or MIME alone), size and page-count limits, PDF/decompression-bomb protection, no path traversal, unique IDs, files stored outside any served directory, uploaded content never executed. One failed document never crashes a shipment's workflow.

**Data retention:** uploaded files and the database stay local. A documented command deletes a shipment and its files; audit events remain unless the whole database is reset.

## Frontend and design

- Design is done in code. One source-of-truth token file: colour roles with light and dark values, type scale in rem, radii, spacing, elevation, motion durations and easings. Theming through CSS variables.
- Styling: CSS Modules + CSS variables. A script test fails on hardcoded colours or sizes outside the token file.
- The brand light blue is for fills and non-text only. Text and icons on light surfaces use a darker brand-ink token that meets 4.5:1. Pastel badges are checked the same way; contrast is computed from tokens in a test.
- Font stack: `-apple-system, BlinkMacSystemFont, "Inter", system-ui, sans-serif`. Apple devices render the system font legitimately; everyone else gets self-hosted Inter (OFL woff2 files). Never bundle SF Pro or SF Symbols (not licensed for web use); no external font or CDN requests.
- A dev-only `/design` route shows every component in every state (default, hover, focus, disabled, loading, empty, error) in both themes.
- Visual direction: the feel of Apple's own macOS apps (Mail, Finder, Notes, Settings), with SnowUI as the structural reference only (layout, palette roles, cards, tables). Clean light theme with matching dark theme; black/white neutrals at fixed opacity steps; one calm system-blue-style accent for primary actions, selection, focus and active states (a black/white "contrast" button stays available for neutral high-emphasis actions; ADR 0031); one light-blue brand colour for fills; a small pastel secondary set; three background and three surface levels; soft grey surfaces with large radii; the font stack above (12/14/16/18/24/32/48/64, plus 11 and 13 for macOS app chrome; regular and semibold); open-licensed icons (Lucide) at a thin stroke. Never copy third-party kit files, components, icons, illustrations or layouts, and never Apple assets.
- Denser than a typical marketing dashboard: compact tables and field lists; Document Inspection uses three panes (source preview, extracted fields, evidence and validation). The right panel is evidence/exception context.
- **Accessibility:** contrast measured at 4.5:1 for text and 3:1 for large text and UI borders; status shown as dot or badge plus text, never colour alone; keyboard navigation; visible focus; labelled controls; `prefers-reduced-motion` respected.
- **Motion:** purposeful and fast — 120–200 ms micro-interactions, up to ~300 ms panels, one or two easings, enter and exit mirrored, animate `transform`/`opacity` only, no layout shift, no motion implying activity that is not happening. CSS first; a motion library only with an ADR.
- Real API states everywhere (loading, empty, error, success). No buttons that do nothing. Demo data clearly labelled. Show only metrics computable from real or labelled demo data.

## Craft and motion standards

Every future session follows these. Visual claims must be verified by screenshots taken and inspected in that session; never claim a visual result that was not looked at.

**Craft checklist** (each item verified by screenshot):
- Pixel alignment to the 4px grid; consistent radii; optical alignment of icons with text; no orphan widths or uneven gutters.
- Typographic hierarchy: at most 3 sizes per view region; tabular numbers in tables; truncation with a tooltip, never overflow.
- Dense mode for tables and field lists without losing legibility; sticky table headers; keyboard row navigation.
- Every component has designed default, hover, focus, active, disabled, loading, empty, error and selected states, in light and dark with visual parity.
- ⌘K command palette (navigation targets); keyboard shortcuts shown with Kbd.
- Zero layout shift on load and on state change; skeletons sized like the final content.
- Status always dot or badge plus text; focus always visible; every control has an accessible name.
- No gradients on data, no decorative illustration copied from anywhere, no fake activity; demo data clearly labelled.

**Two design languages** (ADR 0032):
- **Home** uses the apple.com language: large confident type (hero 48–64px semibold, tracking −0.02 to −0.03em, at most about two lines), generous space, a bento grid of real entry points (24px tile radius, quiet surfaces, one idea per tile), and sections revealed once on scroll. apple.com may be studied for principles only; never copy its layouts, images, wording, icons, fonts or logos, and keep any reference screenshots out of the repo.
- **Working screens** (shipments, inspection, exceptions, review) use the macOS app language: dense and calm. Chrome text is 13px (sidebar items, toolbar, dense tables and body), sidebar section headers are 11px semibold secondary, and page titles are 22–26px semibold at −0.01em. The sidebar is a full-height translucent tinted layer with 28px rows, 16px accent icons and an 8px-radius selection pill that glides. The toolbar is 52px, and its material and hairline appear only after content scrolls under it, where the large page title collapses into the toolbar title. The right inspector is hidden until something is selected, springs in, and is resizable with a remembered width. Toolbar icon buttons have no fill at rest.

**Imagery** (ADR 0033): the product is the image. Use real components and real data: page thumbnails rendered from uploaded documents, live mini-previews in tiles, and a hero shot exported from a DEV synthetic bundle and labelled "Synthetic example" (never held-out data, never invented values). No stock photos, no AI-generated or 3D decorative art, no third-party images. The logo is our own SVG mark.

**Apple-quality standards** (macOS Mail, Finder, Notes, Settings as the target feel: calm, precise, physical; Apple's Human Interface Guidelines may be read for principles only, never copied):
- Typography: the system font on Apple devices, Inter elsewhere; letter-spacing −0.01em at 24–32px and −0.02em at 48px and above; tabular numbers for all data.
- Materials: translucent "vibrancy" surfaces (semi-transparent background plus `backdrop-filter` blur and saturate) for the top bar, sidebar, command palette, menus, popovers and toasts, with an opaque fallback when unsupported or under `prefers-reduced-transparency`. Never behind large scrolling tables. Scrolling must stay smooth on the 8 GB development Mac.
- Depth and lines: hairline separators (0.5px on high-DPI screens, 1px otherwise; drawn with the `--hairline-*` inset-shadow tokens, because Chromium snaps sub-pixel borders up to 1px); layered soft shadows (2–3 faint layers, never one dark shadow); in dark mode, surfaces get slightly lighter as they elevate.
- Accent: one calm system-blue-style accent for selection, the focus ring (a soft glow), primary actions and active states. Contrast tests cover it in both themes.
- Controls: segmented control; toggle with a springing knob; pill buttons; macOS-style selection highlight in lists and tables; Lucide icons at a thinner stroke matched to the type weight.
- Density: tables and Document Inspection follow Mail/Finder density — compact rows, clear hierarchy, quiet chrome.

**Motion spec** (springy, interruptible, continuous, restrained):
- Durations: instant 0, fast 120ms, base 200ms, panel 280ms, emphasized 400ms (large transitions only).
- Easing: standard `cubic-bezier(0.2, 0, 0, 1)`; spring curves via CSS `linear()` approximating a critically damped spring, plus one gentle-bounce spring (bounce only for sheets, drawers, toasts and the toggle knob, never on data).
- Interruptible: CSS transitions (not keyframes) for state changes, so reversing mid-way is smooth.
- Continuity: View Transitions API for route changes and shared elements (e.g. shipment row → shipment detail header, field row → evidence panel), with a graceful fallback.
- Micro-interactions: hover changes tone or elevation only (no layout shift); press scales to 0.97–0.98; the focus ring animates in; the tab underline glides; table row selection and expansion animate via transform or clip where possible; toasts and drawers spring in and mirror out; list entrance stagger ≤ 30ms per item, at most 8 items, first load only.
- Sheets and drawers slide in on a spring. While a modal or sheet is open, the app content behind scales to about 0.98 and dims slightly, and restores on close (disabled under reduced motion). Popovers and menus scale from their anchor point. Everything stays interruptible.
- Numbers animate only when real data changes (never count up on load); no motion implying activity that is not happening; skeletons match the final layout.
- Only `transform` and `opacity` animate (plus `clip-path` where needed); 60 fps on the 8 GB development Mac; no layout thrash.
- `prefers-reduced-motion`: movement becomes instant or opacity-only; View Transitions disabled.
- A motion library (`motion`) only with an ADR showing that a specific animation cannot be done cleanly with CSS transitions, `linear()` springs or the View Transitions API.

## Quality bar

- Type hints with a type checker and linter in CI; unit, integration, API and failure-path tests; frontend tests for core interactions; fast and slow tiers. Model calls mocked in unit tests; real API tests only when marked `integration`.
- Run tests after meaningful changes; report the actual command and result.
- Pinned dependencies, one-command setup, task runner, ADRs in `docs/decisions/`, structured logs with request and job IDs, health endpoint, token counter visible in the app.
- GitHub Actions pinned by commit SHA; least-privilege tokens; gitleaks over full history before anything is published.

## Evaluation (summary)

Seeded synthetic dataset of **50 bundles (20 dev, 30 held-out)** with exact ground truth; held-out uses layout templates not seen in dev; split frozen with manifest and SHA-256 hashes; held-out run once; pre-registration committed with every deviation logged. **Primary metric: discrepancy-detection F1 on the held-out set, full workflow vs deterministic baseline.** Confidence intervals (Wilson; paired bootstrap resampled by bundle); the expected CI width is stated in the pre-registration before any run.

- **Deterministic baseline:** the same text input as the full workflow (text layer or the same cached OCR text), regex/keyword field extraction, then identical normalization, validation and reconciliation. No extraction-model calls; shares cached OCR text.
- **Ablations:** no deterministic validation (from cached extraction); no bounded retry (from cached first attempts); whole-document vs page-scoped prompts.
- **Secondary arm — LLM as checker:** the model is asked to report discrepancies instead of the deterministic rules, to test the "validation is code, never the LLM" design directly. Outputs cached by document, page, model and prompt version. The evaluation script is resumable, throttled, and prints a time and token estimate before it runs — then waits for approval.

## Milestone report format

At the end of each milestone, report: what was done; files created or changed; commands run and their real output (tests, lint, types, build); anything not done or not verified; deviations from this file; open questions. Then stop.
