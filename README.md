# CargoMind

A logistics document intelligence and reconciliation platform. CargoMind turns unstructured shipment documents (commercial invoices, packing lists, bills of lading, purchase orders and related documents) into verified shipment data, with source evidence for every important finding.

AI extraction is one step inside a deterministic workflow: values are validated by code, reconciled across documents, and resolved by a human reviewer, with a full audit trail. Every value is shown as **AI-extracted**, **deterministically validated**, **uncertain** or **human-confirmed**.

## Status

**In development. No results yet.** Nothing has been evaluated, and no metrics are reported. The project is in Phase 1 (documentation). See the phase table in `CLAUDE.md`.

## Documentation

- [Specification and acceptance criteria](docs/spec.md)
- [Architecture](docs/architecture.md)
- [Architecture decision records](docs/decisions/)
- [Evaluation pre-registration (draft)](docs/evaluation/preregistration.md)
- [Threat model](docs/threat-model.md)

## Planned setup

Not yet available. The planned shape (subject to change in Phase 2):

- Requirements: macOS or Linux, Python 3.12+ managed with `uv`, Node (LTS), `make`, and Tesseract OCR (`brew install tesseract` on macOS, `apt install tesseract-ocr` on Debian/Ubuntu) for pages without a text layer.
- `cp .env.example .env`, then fill in values locally (the Gemini API key comes from Google AI Studio, free tier only). Never commit `.env`.
- `make setup`, then `make dev`, then `make test`.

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
