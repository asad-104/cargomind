# CargoMind

A logistics document intelligence and reconciliation platform. CargoMind turns unstructured shipment documents (commercial invoices, packing lists, bills of lading, purchase orders and related documents) into verified shipment data, with source evidence for every important finding.

AI extraction is one step inside a deterministic workflow: values are validated by code, reconciled across documents, and resolved by a human reviewer, with a full audit trail. Every value is shown as **AI-extracted**, **deterministically validated**, **uncertain** or **human-confirmed**.

## Status

The single pre-registered held-out evaluation was run once, on 2026-11-30, and scored with the frozen scorer ([report](docs/evaluation/heldout-report.md)).
- **Result:** on 30 synthetic held-out bundles, the full workflow reached discrepancy-detection F1 0.867 (95% CI 0.742 – 0.969). The deterministic baseline reached 0.018.
- **What the gap measures:** almost all of it comes from the baseline failing on layouts it was not written for. Read the report's caveats before quoting the figure.
- **Data:** all of it is synthetic.
- **Hardening:** Phase 6 (hardening and documentation) is in progress.
- **Publication:** the repository has not been published, and CI has not run yet.

## Documentation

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

## Setup

- **Requirements:** macOS or Linux, Python 3.12+ managed with `uv`, Node (LTS), `make`, and Tesseract OCR (`brew install tesseract` on macOS, `apt install tesseract-ocr` on Debian/Ubuntu).
- **Configuration:** `cp .env.example .env`, then fill in values locally. The Gemini API key comes from Google AI Studio, free tier only. Never commit `.env`.
- **Commands:** `make setup`, then `make dev` (API) and `make frontend-dev` (app). `make check` runs everything CI runs.

Details: [docs/runbook.md](docs/runbook.md).

## Recorded demo (no key)

A static, read-only build of the app on real recorded evaluation outputs for six synthetic bundles (ADR 0042). It never calls the API or a model.

- `make demo-build` builds it into `frontend/dist-recorded/` for GitHub Pages (base path `/cargomind/`, set with `DEMO_BASE`). It is built only, not deployed.
- `make demo-preview` serves it at http://127.0.0.1:4173/cargomind/.
- `make demo-test` checks it with Playwright: no request leaves the static site, labels are on every screen, writes are disabled, there is no layout shift, and screenshots match in both themes.
- `make demo-export` re-exports the snapshot from local recorded runs (`eval/runs`, not in git).

## Data and privacy

- Send **only synthetic or public documents** through the live model path. CargoMind uses the Google Gemini API free tier, which may use inputs to improve Google's products (human reviewers may read them).
- Uploaded files and the database stay on the local machine. Logs never contain document content or secrets.
- v1 is single-user with no authentication. The reviewer name in the audit trail is not verified.
- The recorded demo mode uses only cached outputs from synthetic evaluation documents and is labelled "Recorded demo" on every screen.

## Licence

MIT. See [LICENSE](LICENSE).
