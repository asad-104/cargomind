# Changelog

All notable changes to CargoMind. Dates are commit dates. The project uses [semantic versioning](https://semver.org/) from 1.0.0 on.

## [1.0.0] — 2026-12-10

The first release. The held-out evaluation in it was run once, on 2026-11-30, and is not re-run for this or any later release.

### Product

- **Pipeline:**
  - upload checks (magic bytes, size and page limits, a sandboxed PDF parser);
  - page text from the PDF text layer, with pages that have none sent to the model as images and their excerpts verified by Tesseract;
  - keyword-first document classification;
  - page-scoped LLM extraction with JSON-schema output and bounded retries;
  - normalisation;
  - deterministic validation (`INV-LINE-001`, `INV-TOT-001`, `DOC-WGT-001`, `CNTR-FMT-001`);
  - cross-document reconciliation and exceptions.
- **Evidence:** every field records its document, page, excerpt and whether the excerpt was found on that page. Confidence comes from evidence only (ADR 0009).
- **Review:** corrections, notes, exception resolution and shipment approval, all in an audit trail with the reviewer's name. A model never overwrites a human-confirmed value. Export to JSON and CSV.
- **Model provider:** the Gemini API, free tier (ADR 0026):
  - per-model rate and daily limits, and pause and resume on quota exhaustion;
  - a circuit breaker on 5xx;
  - model-version checks against `models.list` (ADR 0028);
  - a response cache;
  - a token counter in the app.
- **Frontend** (React, TypeScript, Vite):
  - Home, Shipments, Document Inspection (three panes), Exceptions, Review queue, Documents, Activity, Usage and Settings;
  - light and dark themes, a ⌘K command palette, and keyboard navigation;
  - accessibility checks (axe), and motion that respects `prefers-reduced-motion`.
- **Recorded demo:** a static, no-key, read-only build of real recorded outputs on synthetic documents, labelled "Recorded demo" on every screen (ADR 0042). It is live at https://asad-104.github.io/cargomind/.

### Evaluation

- **Synthetic data:** a seeded dataset of 50 shipments (20 dev, 30 held-out). Held-out uses layout families that dev never contained.
- **Pre-registration:** frozen and tagged (`prereg-freeze-v1`, amended once as `prereg-freeze-v1.1`).
- **The single held-out run** (2026-11-30, [report](docs/evaluation/heldout-report.md)):
  - full workflow: discrepancy-detection F1 0.867 (95% CI 0.742–0.969);
  - label-anchored regex baseline: F1 0.018 (0.000–0.043);
  - field accuracy 90.5%;
  - LLM as checker: 0.439.
- **Caveat:** on the dev layouts the baseline was level (0.894 vs 0.902), and a layout-independent baseline was not tested. See the README and [claims.md](docs/claims.md).

### Hardening

- **Security and reliability:**
  - a threat model;
  - a hostile upload corpus (49 cases);
  - failure-mode tests, where a locked database or full disk pauses or fails cleanly;
  - a dependency audit and licence policy.
- **CI** (GitHub Actions, SHA-pinned, read-only token): lint, types, tests, browser motion checks, gitleaks over full history, and a Docker build with a smoke test. The image is never published.

### Added in the release pass (Phase 7)

- **Self-contained browser tests:** a test-only reset helper restores the seeded and empty backends before every test.
- **The `pages` workflow** (manual only) rebuilds and deploys the recorded demo from source.
- **New docs:** [docs/claims.md](docs/claims.md) (every README figure and its source), [docs/pre-publish-audit.md](docs/pre-publish-audit.md), this changelog, and the [v1.0.0 release notes](docs/release-notes-v1.0.0.md).
- **README:** rewritten with the headline caveat, intervals, review screenshots and a quick start.

### Fixed in the release pass

- **The demo favicon** linked from the domain root (a 404 under `/cargomind/`).
- **Docs that said CI had never run.** It has run on every push since 2026-11-09.
- **Hostile corpus size:** "50 cases" → 49.
- **Keyboard focus** fell to the page body when the last exception in view was closed. It now moves to the selected status filter; the keyboard-only flow test checks this.
- **`make setup`** hard-coded the Homebrew Python path. It now takes `PYTHON=`.

[1.0.0]: https://github.com/asad-104/cargomind/releases/tag/v1.0.0
