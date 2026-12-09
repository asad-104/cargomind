<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.svg">
  <img src="assets/banner-light.svg" width="100%" alt="CargoMind: checks shipment documents against each other, with evidence for every finding. 0.867 F1 on 30 synthetic held-out shipments.">
</picture>

<p align="center">
  <a href="https://asad-104.github.io/cargomind/"><img src="https://img.shields.io/badge/Live_demo-no_key_needed-0F766E?style=flat-square" alt="Live demo, no key needed"></a>
  <img src="https://img.shields.io/badge/Python-3.12-0F766E?style=flat-square" alt="Python 3.12">
  <img src="https://img.shields.io/badge/TypeScript-React-0F766E?style=flat-square" alt="TypeScript and React">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-0F766E?style=flat-square" alt="MIT licence"></a>
  <a href="https://github.com/asad-104/cargomind/actions/workflows/ci.yml"><img src="https://github.com/asad-104/cargomind/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status"></a>
</p>

**CargoMind reads shipment documents (commercial invoices, packing lists, bills of lading, purchase orders), extracts their fields with an LLM, then checks every value in code and across documents.** Each finding links to the page and excerpt it came from. A person resolves the exceptions, with a full audit trail. The LLM does one job, extraction; validation is code, never the model.

**[Open the live demo](https://asad-104.github.io/cargomind/)**: a static, read-only build on real recorded outputs from synthetic documents. It never calls a model and needs no key.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/demo-dark.png">
  <img src="assets/demo-light.png" width="100%" alt="CargoMind's recorded demo: a synthetic commercial invoice on the left, its extracted fields in the middle labelled Validated or AI-extracted, and on the right the evidence for gross weight, 6,588.8 kg, with the source excerpt found on the cited page.">
</picture>

## Results at a glance

One pre-registered held-out run, scored once with a frozen scorer ([full report](docs/evaluation/heldout-report.md)).

| What was measured | Result |
|---|---|
| Discrepancy detection, full workflow | **0.867 F1** on 86 planted discrepancies across 30 synthetic held-out shipments |
| Field extraction accuracy | **90.5%** |
| Same keys, with an LLM as the checker instead of code rules | **0.439 F1** (rules: 0.867) |
| Automated tests | **789** |

**Status:** the single pre-registered held-out run is done; Phase 6 (hardening and documentation) is in progress.

**Caveats:** the shipments are synthetic, made by the same author as the system. One model was used (`gemini-3.5-flash-lite`), on one run. 30 shipments is a small sample, so the intervals in the report are wide.

## Architecture

```mermaid
flowchart TB
  subgraph model ["1 · Read (LLM, bounded)"]
    direction LR
    U[Upload<br/>size, type, page checks] --> T[Text layer<br/>or OCR per page] --> E[LLM extraction<br/>one page per call,<br/>schema-validated]
  end
  subgraph code ["2 · Check (deterministic code)"]
    direction LR
    N[Normalise<br/>units, dates, currency] --> PV[Excerpt check<br/>value on the cited page?] --> VA[Validation rules<br/>arithmetic, check digits] --> RC[Reconciliation<br/>across documents]
  end
  subgraph human ["3 · Decide (person)"]
    direction LR
    EX[Exceptions] --> HR[Human review] --> AU[(Audit trail)]
  end
  model --> code --> human
```

A modular monolith: one FastAPI process with an in-process worker, SQLite, local file storage and a React + TypeScript + Vite frontend. The only external service is the Gemini API, called from the backend. The frontend can switch to a recorded data source, which is how the static demo works. Details are in [docs/architecture.md](docs/architecture.md) and the [decision records](docs/decisions/).

<details>
<summary><b>How to run</b></summary>
<br>

**The demo, without a key:**

```bash
make demo-build      # static build in frontend/dist-recorded/ (base path /cargomind/)
make demo-preview    # serves it at http://127.0.0.1:4173/cargomind/
make demo-test       # Playwright: no request leaves the site, writes disabled, screenshots match
```

**The full app:** macOS or Linux, Python 3.12+ with `uv`, Node (LTS), `make`, and Tesseract OCR (`brew install tesseract` or `apt install tesseract-ocr`).

```bash
cp .env.example .env   # fill in locally; the Gemini key comes from Google AI Studio (free tier only)
make setup
make dev               # API
make frontend-dev      # app
make check             # everything CI runs
```

Setup, debugging, backup, recovery and reproduction are in the [runbook](docs/runbook.md).

Never commit `.env`. Send only synthetic or public documents through the live model path: the Gemini free tier may use inputs to improve Google's products.

</details>

<details>
<summary><b>Evaluation method</b></summary>
<br>

- **Pre-registered.** Metrics, arms, prompts, schemas, tolerances, the baseline and the random seed were frozen and tagged before the held-out run ([pre-registration](docs/evaluation/preregistration.md)).
- **Held out by layout.** Held-out shipments use document template families that the development set never contained.
- **Run once, scored once.** No held-out document or model answer was opened before scoring.
- **Planted discrepancies.** Each synthetic shipment carries known errors (mismatches across documents, wrong totals, bad container check digits, missing values) or none, so detection can be scored as precision, recall and F1.
- **Arms compared:** the full workflow; a deterministic regex baseline; ablations without validation, without retries and with whole-document prompts; and an LLM as the checker.

</details>

<details>
<summary><b>Limitations</b></summary>
<br>

- **Synthetic data, one author.** The documents, the planted errors and the system were built by the same person.
- **One model, one run.** Results may differ with another model or on a rerun.
- **Small sample.** 30 held-out shipments and 86 planted discrepancies.
- **The baseline was not adapted to the held-out layouts.** Its regexes were written from the development layouts only, so the comparison measures generalisation to new layouts, not a tuned baseline.
- **Single user, no authentication.** The reviewer name in the audit trail is not verified.

The full list is in [docs/limitations.md](docs/limitations.md).

</details>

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

- [Specification and acceptance criteria](docs/spec.md)
- [Architecture](docs/architecture.md)
- [Architecture decision records](docs/decisions/)
- [Evaluation pre-registration](docs/evaluation/preregistration.md) and [held-out report](docs/evaluation/heldout-report.md)
- [Runbook](docs/runbook.md): setup, run, debug, backup, recovery, reproduction
- [Threat model](docs/threat-model.md) and [failure modes](docs/failure-modes.md)
- [Known limitations](docs/limitations.md)
- [Data card](docs/data-card.md)
- [Performance and cost](docs/performance.md)
- [Acceptance-criteria coverage](docs/ac-coverage.md)
- [Dependency licences](docs/licences.md)
- [Accessibility](docs/accessibility.md) and [browser support](docs/browser-support.md)

</details>

## Built with

Python, FastAPI, SQLAlchemy, SQLite, the Google Gemini API, Tesseract, React, TypeScript and Vite.

**AI assistance:** written with Claude Code (Anthropic) as a coding assistant. Every commit it contributed to carries a `Co-Authored-By` trailer.

## Licence

MIT. See [LICENSE](LICENSE).
