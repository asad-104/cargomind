# CargoMind — Known limitations

What CargoMind does not do, or does only partly. Each item names where it is documented in more detail.

## Product scope

- **Single user, no authentication.** The API has no login and no access control. The reviewer name is entered in the app and recorded in the audit trail, but it is not authenticated (ADR 0023; spec §3). The API binds to `127.0.0.1` by default; exposing it on a network exposes everything.
- **No multi-tenancy or role separation.** Any user of the app can correct, resolve, approve and delete.
- **Manual shipment grouping.** The user creates a shipment and uploads documents into it. There is no automatic cross-shipment matching or document-to-shipment assignment (spec §3).
- **File types and document types:**
  - **File formats:** PDF, PNG and JPEG only.
  - **Document types:** six have extraction schemas. A seventh, other/unknown, is classified but not extracted.
  - **Language:** English. Prompts, classification cues and OCR (Tesseract `eng`) assume it.
- **No external transactions.** The app does no customs filing, booking, payment or e-mail; export is JSON and CSV files.
- **Local storage only.** SQLite in WAL mode on one machine, one in-process worker and one document at a time. This is sized for a single reviewer, not for concurrent load. There is no hosted deployment; the recorded demo is static.

## AI and data

- **One model.** Every reported result used `gemini-3.5-flash-lite` on the free tier.
  - The fallback model has not been verified live and is disabled by default.
  - The Mistral adapter is dormant and unverified.
  - Results may not transfer to other models or versions.
- **Free-tier terms.** Google may use inputs to improve its products, and human reviewers may read them. Only synthetic or public documents may be sent. The app cannot detect whether an uploaded document is real ([threat-model.md](threat-model.md) §7).
- **Quotas and limits:**
  - **Free-tier quotas** limit throughput (500 requests a day on the primary model, as configured). When a daily quota is used up, processing pauses until midnight Pacific time.
  - **The limits are configuration.** Google can change them without notice.
- **Model version changes are only partly detectable.** Only changes that Google exposes in `models.list` can be detected; the per-call `modelVersion` echoes the model ID (ADR 0028).
- **Confidence is evidence-based, not calibrated.** A field is `uncertain` when its excerpt cannot be found on the cited page. There is no probability, and the model's self-reported confidence is never shown (ADR 0009).
- **Run-to-run variation.** At temperature 0 the same input can still return different answers between runs (dev-19 in dev pass 3). Cached responses make reprocessing repeatable, but a fresh request may differ.
- **Scanned pages.** Values on image pages that Tesseract cannot confirm stay uncertain, so they need more review (ADR 0027). This is by design: an unconfirmed value is flagged rather than silently trusted.

## Evaluation

The evaluation's limits are set out in [evaluation/heldout-report.md](evaluation/heldout-report.md) ("Threats to validity") and the pre-registration §11.
- **Synthetic data only.** No result has been measured on real shipment documents ([data-card.md](data-card.md)).
- **A single author.** The same person wrote the generator (including the held-out layouts), the prompts and the baseline.
- **A small held-out set:** 30 bundles. Single-arm intervals for A are about ±0.11.
- **One run.** A single held-out run with one model version. It is never re-run.
- **The baseline is label-anchored.** It was restricted to the dev layouts by design, so the A − B margin measures robustness to unseen layouts. It is not a comparison with a baseline written for those layouts.

## Platform and operations

- **Memory caps on macOS are polled, not enforced by the OS.** `setrlimit` is refused on this macOS version.
  - **How they are enforced:** for the PDF parse sandbox and Tesseract, the parent polls RSS every 50 ms and kills the child; the parse sandbox also has an in-process watchdog.
  - **Overshoot:** a fast allocation can overshoot the cap before the kill. In one observation on 2026-11-09, with a 256 MB cap, a 1.5 GB allocation was killed at about 311 MB RSS.
  - **Linux:** `setrlimit` is applied as well.
  - **Tests:** `backend/tests/test_sandbox_and_probe.py`.
- **Development machine.** Development used an 8 GB Apple-silicon Mac, and the defaults are kept light for it. Performance on other machines was not measured ([performance.md](performance.md) §4).
- **In-memory breaker state.** The circuit breaker lives in memory, so a restart clears it. Request and token counts come from the persistent usage ledger.
- **Power loss.** It may lose the last committed transactions; this is not tested ([failure-modes.md](failure-modes.md)).
- **CI has never run.** No push has been approved. The Docker image has never been built, the audit and gitleaks jobs have run only locally, and the CI workflow has been checked as text only ([threat-model.md](threat-model.md) §10).
- **Dependency audits are run on demand,** not continuously (no Dependabot).
- **The Docker image is never published.** Tesseract (GPL) would be redistributed (ADR 0026), so the image is built in CI only.

## Frontend and accessibility

- **Browsers.** Chromium and WebKit (Safari engine) are tested. Firefox and iOS Safari are not, and the app is designed for desktop ([browser-support.md](browser-support.md)).
- **Assistive technology.** Screen-reader support was checked manually with VoiceOver only. NVDA and JAWS are not tested, and 200% zoom and large system text were not tested systematically ([accessibility.md](accessibility.md)).
- **Frame-time figures** were measured headless. Headed Safari was not measured.
- **The recorded demo is read-only.** It shows six recorded bundles; uploads and review actions are disabled there.
