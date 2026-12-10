<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.svg">
  <img src="assets/banner-light.svg" width="100%" alt="CargoMind: checks shipment documents against each other and shows the source evidence for its findings. On unseen layouts of 30 synthetic shipments, the full workflow kept discrepancy-detection F1 0.867 while a label-anchored regex baseline collapsed to 0.018; a layout-independent baseline was not tested.">
</picture>

<p align="center">
  <a href="https://asad-104.github.io/cargomind/"><img src="https://img.shields.io/badge/Live_demo-recorded,_synthetic_data-0F766E?style=flat-square" alt="Live demo: recorded, synthetic data"></a>
  <img src="https://img.shields.io/badge/Python-3.12-0F766E?style=flat-square" alt="Python 3.12">
  <img src="https://img.shields.io/badge/TypeScript-React-0F766E?style=flat-square" alt="TypeScript and React">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-0F766E?style=flat-square" alt="MIT licence"></a>
  <a href="https://github.com/asad-104/cargomind/actions/workflows/ci.yml"><img src="https://github.com/asad-104/cargomind/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status"></a>
</p>

## The problem

A shipment travels with several documents written by different parties: a commercial invoice, a packing list, a bill of lading, a purchase order. They should agree on weights, package counts, container numbers, parties and references, and often they do not. Checking them by hand is slow, and a value copied wrongly from a PDF looks exactly like a right one.

**CargoMind reads those documents, extracts their fields with an LLM, then checks every value in code: on the page it came from, within the document, and across the shipment's documents.** Each finding links to the page and excerpt behind it. A person resolves the exceptions, and every decision goes to an audit trail. The model reads (field extraction, plus document classification when keyword rules are inconclusive); validation and reconciliation are code, never the model.

## Result, with its caveat

One pre-registered held-out run on **30 synthetic shipments whose document layouts were never seen in development**, scored once with a frozen scorer ([report](docs/evaluation/heldout-report.md)):

> **On unseen layouts, a label-anchored regex baseline collapsed (F1 0.018) while the full workflow kept F1 0.867. A layout-independent baseline was not tested.**

| What was measured (held-out, 86 planted discrepancies) | Result | 95% interval |
|---|---|---|
| Discrepancy detection F1, full workflow | **0.867** (78 found, 16 false alarms, 8 missed) | 0.742 – 0.969 |
| Discrepancy detection F1, regex baseline | **0.018** | 0.000 – 0.043 |
| Difference (paired by shipment) | **+0.848** | +0.727 to +0.953 |
| Field extraction accuracy, full workflow | **90.5%** (3,503 of 3,871 values) | 89.5 – 91.4% |
| Same pipeline, but an LLM checks for discrepancies instead of code rules | **0.439** F1 | 0.327 – 0.566 |

**Read this before quoting it:**
- **It measures robustness to new layouts, not "AI versus rules".** On the development layouts the same baseline was level with the full workflow (dev pass 3: 0.894 vs 0.902). Its regexes were written from those layouts only, by design, and on held-out it read 31 of 3,871 field values correctly. A baseline written for the new layouts, or one that searches for format-shaped tokens without labels, was not tested ([baseline diagnostic](docs/evaluation/heldout-b-diagnostic.md)).
- **Synthetic data, one author.** The same person wrote the generator, the planted errors, the prompts and the baseline. Nothing was measured on real shipment documents.
- **Small and single.** 30 shipments, one model (`gemini-3.5-flash-lite`), one run, so the intervals are wide.

## How it works

```mermaid
flowchart TB
  subgraph model ["1 · Read (LLM, bounded)"]
    direction LR
    U[Upload<br/>type, size, page checks] --> T[Page text from the PDF text layer;<br/>pages without one go to the model as images] --> E[LLM extraction<br/>one page per call,<br/>schema-validated]
  end
  subgraph code ["2 · Check (deterministic code)"]
    direction LR
    N[Normalise<br/>units, dates, currency] --> PV[Excerpt check<br/>value on the cited page?<br/>Tesseract for image pages] --> VA[Validation rules<br/>arithmetic, check digits] --> RC[Reconciliation<br/>across documents]
  end
  subgraph human ["3 · Decide (person)"]
    direction LR
    EX[Exceptions] --> HR[Human review] --> AU[(Audit trail)]
  end
  model --> code --> human
```

- **Every value carries its evidence:** document, page, source excerpt, and whether the excerpt was found on that page. A value whose excerpt cannot be found is marked uncertain; no model-reported confidence is shown ([ADR 0009](docs/decisions/0009-provenance-and-confidence.md)).
- **Four kinds of value are kept apart:** AI-extracted, deterministically validated, uncertain, and human-confirmed. The model never overwrites a value a person confirmed.
- **The model is bounded:** fixed call budgets per page and per document, bounded retries, and a pause (never invented output) when the API fails or a quota runs out. Document text is treated as data, not instructions, with injection tests.
- **Architecture:** a modular monolith. One FastAPI process with an in-process worker, SQLite, local file storage, and a React + TypeScript + Vite frontend. The only external service is the Gemini API, called from the backend. Details: [architecture](docs/architecture.md) and [decision records](docs/decisions/).

## The review UI

Screens from the recorded demo. All shipments are synthetic: `dev-` bundles come from development, `ho-` bundles from the held-out run.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/demo-dark.png">
  <img src="assets/demo-light.png" width="100%" alt="A synthetic commercial invoice on the left, its extracted fields in the middle labelled Validated or AI-extracted, and on the right the evidence for gross weight, 6,588.8 kg, with the source excerpt found on the cited page.">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/review-inspection-dark.png">
  <img src="assets/review-inspection-light.png" width="100%" alt="Document inspection of a synthetic packing list: the page preview on the left and its fields on the right, each labelled Validated, AI-extracted or Uncertain, with reconciliation results such as Matches, Needs review and Mismatch.">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/review-exceptions-dark.png">
  <img src="assets/review-exceptions-light.png" width="100%" alt="The exceptions worklist: 57 open exceptions across synthetic shipments, each with a severity, the field and rule or mismatch type, the documents involved and its status.">
</picture>

## Live demo

**[asad-104.github.io/cargomind](https://asad-104.github.io/cargomind/)** is a **recorded, read-only** build: real outputs recorded from the evaluation runs on **synthetic documents** (dev-02 and dev-08 from development; ho-04, ho-09, ho-11 and ho-20 from the held-out run). It never calls a model, needs no key, and every screen is labelled "Recorded demo". To rebuild and redeploy it from source, see the [runbook](docs/runbook.md#9-recorded-demo-build-and-deploy).

## Evaluation method

- **Pre-registered and frozen.** Metrics, arms, the decision rule, prompts, schemas, tolerances, the baseline and the random seed were committed and tagged (`prereg-freeze-v1`, amended once as `prereg-freeze-v1.1`) before the held-out run. A test checks every frozen file's hash ([pre-registration](docs/evaluation/preregistration.md)).
- **Held out by layout.** Held-out shipments use three document template families that the development set never contained.
- **Run once, scored once** on 2026-11-30. No held-out document or model answer was opened before scoring ([run log](docs/evaluation/run-log.md)).
- **Planted discrepancies.** Each synthetic shipment carries known errors (cross-document mismatches, wrong totals, bad container check digits, missing values, net weight above gross) or none, so detection is scored as precision, recall and F1. Intervals: paired bootstrap by shipment (10,000 resamples) and Wilson.
- **Arms:** the full workflow; the deterministic baseline (same page text, regex extraction, identical checks); ablations without validation, without retries and with whole-document prompts; and an LLM as the checker.
- **History in the open.** Three development passes and the defects they found are in the pre-registration's [dev history (§17)](docs/evaluation/preregistration.md#17-dev-history-dev-split-only-none-of-these-is-an-evaluation-result) and the [dev-pass reports](docs/evaluation/). The one deviation, a descriptive count correction logged before the run, is in the [deviation log (§12)](docs/evaluation/preregistration.md#12-deviation-log).

## Limitations

- **Synthetic data only**, made by the same author as the system ([data card](docs/data-card.md)).
- **One model, one run, 30 shipments.** Results may differ with another model, on a rerun, or on real documents.
- **The baseline comparison is narrow** (see the caveat above).
- **Free tier.** Throughput is limited by daily quotas, and Google may use inputs to improve its products, so only synthetic or public documents may be sent.
- **Single user, no authentication.** The reviewer name in the audit trail is not verified; the API binds to localhost.

The full list: [docs/limitations.md](docs/limitations.md).

## Quick start

**The recorded demo, no key:** needs Node (LTS) and `make`.

```bash
git clone https://github.com/asad-104/cargomind.git && cd cargomind
make frontend-setup
make demo-build && make demo-preview   # http://127.0.0.1:4173/cargomind/
```

**The full app:** macOS or Linux, Python 3.12 with [`uv`](https://docs.astral.sh/uv/), Node (LTS), `make`, and Tesseract OCR (`brew install tesseract`, or `apt install tesseract-ocr tesseract-ocr-eng`).

```bash
make setup                         # locked install; on Linux: make setup PYTHON=python3.12
cp .env.example .env               # optional: add a Gemini API key (Google AI Studio, free tier)
make dev                           # API on 127.0.0.1:8000
make frontend-dev                  # app on http://127.0.0.1:5173/
make check                         # lint, types, tests, licence policy, secret scan (needs gitleaks)
```

Without a key the app still runs, and uploads pause with `model_unconfigured`. Never commit `.env`. Setup, debugging, backup, recovery and evaluation reproduction are in the [runbook](docs/runbook.md).

<details>
<summary><b>Project structure</b></summary>
<br>

| Path | What |
|---|---|
| `backend/src/cargomind/api` | versioned REST API (`/api/v1`) |
| `backend/src/cargomind/services` | use cases; the only layer that touches adapters and the database |
| `backend/src/cargomind/pipeline` | pure logic: normalisation, validation, reconciliation (no I/O, enforced by a test) |
| `backend/src/cargomind/adapters` | Gemini client, OCR, uploads, storage |
| `backend/src/cargomind/worker` | in-process background jobs |
| `eval/` | synthetic data generator, arms, scorer and statistics |
| `frontend/` | React + TypeScript + Vite app, including the recorded demo |
| `docs/` | spec, architecture, decision records, threat model, evaluation reports |

</details>

<details>
<summary><b>Documentation</b></summary>
<br>

- [Specification and acceptance criteria](docs/spec.md) and [acceptance-criteria coverage](docs/ac-coverage.md)
- [Architecture](docs/architecture.md) and [decision records](docs/decisions/)
- [Pre-registration](docs/evaluation/preregistration.md), [held-out report](docs/evaluation/heldout-report.md) and [run log](docs/evaluation/run-log.md)
- [Claims ledger](docs/claims.md): every figure in this README and where it comes from
- [Runbook](docs/runbook.md), [threat model](docs/threat-model.md) and [failure modes](docs/failure-modes.md)
- [Known limitations](docs/limitations.md) and [data card](docs/data-card.md)
- [Performance and cost](docs/performance.md) and [dependency licences](docs/licences.md)
- [Accessibility](docs/accessibility.md) and [browser support](docs/browser-support.md)
- [Pre-publication audit](docs/pre-publish-audit.md) and [changelog](CHANGELOG.md)

</details>

## Tech stack

Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite and pytest; the Google Gemini API (free tier) and Tesseract OCR; React, TypeScript, Vite, CSS Modules, Vitest and Playwright; GitHub Actions for CI.

## How this was built

I designed and directed CargoMind: the product scope, architecture, evaluation design (pre-registration, frozen held-out set, single run) and every review decision. The implementation was written with an AI coding assistant (Claude Code) working under my direction, with each milestone reviewed against written acceptance criteria before the next began. The assistant is not part of the product or the evaluated system, which calls only the Gemini API.

## Licence

MIT. See [LICENSE](LICENSE).
