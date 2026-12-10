# CargoMind — Claims ledger

Every factual claim in the README and the banner, and the figures that other docs repeat, mapped to the committed file that supports it. Checked on 2026-12-10, against the README as committed in `ae409ef` and as rewritten after it.

**Rule:** a claim with no committed source is removed. A claim worded more strongly than its source is corrected. All evaluation figures come from the single held-out run (2026-11-30). They are never recomputed here: each is read from the scored summary `docs/evaluation/heldout-1.json` (SHA-256 `955c1565…7dcb`, as recorded in `heldout-report.md`) or from the report itself.

## 1. Headline and results table

| # | Claim (current wording) | Source | Figure in the source | Status |
|---|---|---|---|---|
| H1 | On unseen layouts, a label-anchored regex baseline collapsed (F1 0.018)… | `heldout-1.json` `detection.B.pooled.f1`; `heldout-report.md` "Outcome" | 0.01818 (TP 2, FP 132, FN 84) | Supported |
| H2 | …while the full workflow kept F1 0.867 | `heldout-1.json` `detection.A.pooled.f1` | 0.86667 (TP 78, FP 16, FN 8) | Supported |
| H3 | A layout-independent baseline was not tested | `heldout-report.md` "Threats to validity"; `heldout-b-diagnostic.md` | "Not tested: a layout-independent deterministic baseline" | Supported (a stated absence) |
| H4 | "Unseen layouts": held-out documents use template families that dev never contained | `preregistration.md` §4 (line 124); `data-card.md` "Layouts" | Dev F1–F2, held-out F3–F5 | Supported |
| R1 | 30 synthetic shipments, 86 planted discrepancies | `heldout-1.json` `bundles`; `heldout-report.md` "Outcome" | 30 bundles; 86 ground-truth keys (= A's TP + FN) | Supported |
| R2 | A: 0.867, interval 0.742 – 0.969 | `heldout-1.json` `bootstrap.A` | 0.8667 (0.7419 – 0.9686) | Supported |
| R3 | 78 found, 16 false alarms, 8 missed | `heldout-1.json` `detection.A.pooled` | tp 78, fp 16, fn 8 | Supported |
| R4 | B: 0.018, interval 0.000 – 0.043 | `heldout-1.json` `bootstrap.B` | 0.0182 (0.0 – 0.0433) | Supported |
| R5 | Difference +0.848, paired by shipment, +0.727 to +0.953 | `heldout-1.json` `bootstrap["A - B"]`; report: 10,000 resamples, seed 20261117 | 0.8485 (0.7268 – 0.9531) | Supported |
| R6 | Field accuracy 90.5% (3,503 of 3,871), 89.5 – 91.4% | `heldout-1.json` `fields.A.field_accuracy.all` | 3503 / 3871 = 0.9049; Wilson 0.8953 – 0.9138 | Supported |
| R7 | LLM as checker: 0.439, 0.327 – 0.566 | `heldout-1.json` `bootstrap.C` | 0.4393 (0.3269 – 0.5658) | Supported |
| R8 | Dev pass 3: baseline 0.894 vs full workflow 0.902 | `dev-pass-3.json` `detection.{A,B}.pooled.f1`; `preregistration.md` §17 | 0.9023 and 0.8936, 20 dev bundles | Supported |
| R9 | On held-out the baseline read 31 of 3,871 field values correctly | `heldout-1.json` `fields.B.field_accuracy.all` | 31 / 3871 | Supported |
| R10 | One model, `gemini-3.5-flash-lite`, one run | `heldout-report.md` "Model calls, versions" | One model ID and one API-returned version in every arm | Supported |
| R11 | Run once and scored once, on 2026-11-30; no held-out document or model answer opened before scoring | `heldout-report.md` header; `run-log.md` | "Inspection before scoring: none" | Supported (the author's record) |
| R12 | Pre-registered and frozen; tags `prereg-freeze-v1` and `v1.1`; a test checks every frozen file's hash | `preregistration.md` §15, §18; `backend/tests/test_prereg_freeze.py` | Tags exist; the test passes in `make check` | Supported |
| R13 | One deviation, a descriptive count correction logged before the run | `preregistration.md` §12; `heldout-report.md` "Deviations" | Deviation 1 (scanned-page counts) | Supported |
| R14 | Three dev passes and the defects they found | `preregistration.md` §17; `dev-pass-{1,2,3}.md` | Passes 1–3, defects B1–B8, a1, a2 | Supported |

## 2. Product and architecture claims

| # | Claim | Source | Status |
|---|---|---|---|
| P1 | The model does field extraction, plus document classification when keyword rules are inconclusive | `architecture.md` (classification flow; "the only agentic part"); `backend/src/cargomind/pipeline/classification.py` | Supported (corrected, see W3) |
| P2 | Validation and reconciliation are code, never the model | `architecture.md` layers; `backend/tests/test_unit_core.py::test_layer_imports` (pipeline imports no I/O or model client) | Supported |
| P3 | Pages without a text layer go to the model as images; Tesseract only verifies excerpts | ADR 0027; `heldout-report.md` "Page route" (7 image pages, `extract-image-v2`) | Supported (corrected, see W6) |
| P4 | A value whose excerpt cannot be found on the cited page is marked uncertain; no model-reported confidence is shown | ADR 0009; `limitations.md` "AI and data" | Supported |
| P5 | The model never overwrites a human-confirmed value | spec ACs on review; `ac-coverage.md` | Supported |
| P6 | Fixed call budgets, bounded retries, pause instead of invented output | `runbook.md` §1 (budget defaults); `failure-modes.md` | Supported |
| P7 | Injection tests | `heldout-report.md` "Prompt injection" (0 of 4 succeeded in A); `test_page_routes.py::test_injection_page_through_gemini_adapter`, `test_pipeline_e2e.py::test_injected_control_fields_are_rejected` | Supported |
| P8 | The API binds to localhost; no authentication | `runbook.md` §1 "Server"; ADR 0023 | Supported |
| P9 | Without a key the app runs and uploads pause with `model_unconfigured` | `runbook.md` §1 "Configuration" | Supported |

## 3. Demo and screenshots

| # | Claim | Source | Status |
|---|---|---|---|
| D1 | The live demo is recorded, read-only, needs no key and never calls a model | `pre-publish-audit.md` §1 (deployed bundle checked: no `/api/v1`, no model URLs, no keys); `make demo-test` (no request leaves the site) | Supported |
| D2 | It shows dev-02, dev-08, ho-04, ho-09, ho-11 and ho-20, all synthetic | `runbook.md` §9; `frontend/recorded/public/recorded/index.json` | Supported |
| D3 | Every screen is labelled "Recorded demo" | `frontend/tests/recorded/demo.spec.ts` (labels checked); screenshots in `frontend/visual-baseline/recorded/` | Supported |
| D4 | Demo screenshot alt text: gross weight 6,588.8 kg with the source excerpt on the cited page | `frontend/recorded/public/recorded/r/` (three records hold 6588.8); `assets/demo-*.png` | Supported |
| D5 | Exceptions screenshot: 57 open exceptions | `assets/review-exceptions-*.png`, copied from `frontend/visual-baseline/recorded/exceptions-*.png` | Supported (the recorded snapshot) |

## 4. Figures repeated in other docs

| Doc | Claim | Source | Status |
|---|---|---|---|
| `limitations.md` | Single-arm intervals for A are about ±0.11 | `bootstrap.A`: 0.742 – 0.969 around 0.867 (−0.125 / +0.102) | Supported as "about" |
| `threat-model.md`, `data-card.md` | Hostile upload corpus: 49 cases | `backend/tests/helpers/hostile.py`; pinned by `test_docs_references.py::test_threat_model_states_the_corpus_size` | Supported. Commit `896176b`'s message says "50 cases"; history is not rewritten. |
| `threat-model.md` gap 5, `architecture.md`, `runbook.md` §10 | CI runs on every push and pull request; run #27 (`ae409ef`) was the first with every Phase 6 job, and all passed | GitHub Actions run history (`gh run list --workflow ci.yml`) | Supported. **Corrected:** the Phase 6 text said CI had never run, which was wrong (runs #1–#27 exist). |
| `performance.md` | Request, token and latency figures per arm | `heldout-1.json` `model_calls`; `docs/performance/ui-frames-2026-12-09.json` | Supported |
| `data-card.md` | Oracle F1 = 1.0 on dev | `backend/tests/test_eval_oracle.py` | Supported (runs in `make check`) |

## 5. Removed or corrected wording

Every change to the README (from `ae409ef`) and the banner, with the reason.

| # | Before (`ae409ef`) | After | Reason |
|---|---|---|---|
| W1 | Banner: tagline "Checks shipment documents against each other, with evidence for every finding"; card "0.867 F1 / on 30 synthetic held-out shipments"; README alt text the same | Card: "0.867 F1 / full workflow, unseen layouts / regex baseline: 0.018 (label-anchored) / 30 synthetic shipments · see caveats"; alt and SVG description carry the full caveat | A headline figure must carry its caveat |
| W2 | Results table row "Automated tests: **789**" | Removed | No committed source; the real counts differ (688 backend tests collected, 1 of them `integration`; plus frontend unit and Playwright tests) and change with every commit |
| W3 | "The LLM does one job, extraction" | "The model reads (field extraction, plus document classification when keyword rules are inconclusive)" | Too strong: the model also classifies when rules are inconclusive (architecture.md) |
| W4 | "Discrepancy detection, full workflow: 0.867 F1 on 86 planted discrepancies…" with no baseline figure | Table with A, B, the paired difference and 95% intervals, plus the quoted headline sentence | The comparison and its uncertainty were missing |
| W5 | Caveats: synthetic, one model, small sample | Adds: it measures robustness to new layouts, not "AI versus rules"; the baseline was level on dev (0.894 vs 0.902); B read 31 of 3,871 values; a layout-independent baseline was not tested | The dev result and the untested baseline change how the headline should be read |
| W6 | Diagram: "Text layer or OCR per page" | "Page text from the PDF text layer; pages without one go to the model as images", and "Tesseract for image pages" in the excerpt check | Inaccurate: Tesseract only verifies; image pages go to the model (ADR 0027) |
| W7 | "**Status:** … Phase 6 (hardening and documentation) is in progress." | Removed | Stale |
| W8 | Badge "Live demo, no key needed" | "Live demo: recorded, synthetic data" | The link must be labelled recorded and synthetic |
| W9 | "a static, read-only build on real recorded outputs from synthetic documents" | Live demo section names the bundles, "recorded, read-only", "every screen is labelled Recorded demo" | Clearer labelling; content unchanged |
| W10 | "Same keys, with an LLM as the checker instead of code rules: 0.439 F1 (rules: 0.867)" | "Same pipeline, but an LLM checks for discrepancies instead of code rules: 0.439 F1 (0.327 – 0.566)" | Adds the interval; "same keys" was jargon |
| W11 | Limitations: "The baseline was not adapted to the held-out layouts…" | Moved into the caveat block, with the dev figures | Same claim, placed next to the headline |
| W12 | "**AI assistance:** written with Claude Code (Anthropic) as a coding assistant. Every commit it contributed to carries a `Co-Authored-By` trailer." | "How this was built": the author's own statement of their role (scope, architecture, evaluation design, review decisions) and that the implementation was written with Claude Code under their direction, each milestone reviewed against written acceptance criteria | Wording supplied by the author. The milestone reviews are the phase reports and stops required by `CLAUDE.md` rule 10. The trailer sentence was dropped because the trailer may be switched off for future commits. |
| W13 | "make check  # everything CI runs" | "lint, types, tests, licence policy, secret scan (needs gitleaks)" | Not identical: CI also runs the audit, motion checks and the Docker build |
| W14 | — | New sections: The problem, Review UI (two new recorded screenshots), Evaluation method links (run log, §12, §17, dev passes), Quick start with `PYTHON=` for Linux, Tech stack | Requested completeness |
