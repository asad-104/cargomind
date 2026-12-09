# CargoMind — Data card

Every dataset in this repository, where it came from, and how it may be used. Short version: everything is synthetic, generated in code from fixed seeds. No real shipment document and no personal data was ever used, and only synthetic documents were sent to the model API (CLAUDE.md rule 6).

## 1. Datasets

| Dataset | Location | What it is | Size | Committed |
|---|---|---|---|---|
| Evaluation set, dev split | `eval/datasets/dev/` | Synthetic shipment bundles (PDFs plus `truth.json`) | 20 bundles, 92 documents, 101 pages (8 scanned) | Yes |
| Evaluation set, held-out split | `eval/datasets/heldout/` | Same generator, unseen layout families | 30 bundles, 128 documents, 141 pages (7 scanned) | Yes |
| Dataset manifest | `eval/datasets/manifest.json` | SHA-256 of every file, split assignment, seed, generator commit, overall hash | 1 file | Yes |
| Evaluation results | `docs/evaluation/*.json`, `*.md` | Scored outputs of dev passes 1–3 and the single held-out run; the counts-only B diagnostic | — | Yes |
| Run workspaces and caches | `eval/runs/`, `eval/cache/` | Per-run databases, cached model responses, OCR page text | Local only | **No** (gitignored) |
| Recorded demo snapshot | `frontend/recorded/` | Read-only API snapshots exported from the run databases for the no-key demo | 1,433 files; 6 bundles | Yes |
| Feasibility outputs | `docs/evaluation/feasibility-2026-11-16-outputs.json` | Raw requests and responses of the first live check on 3 synthetic pages | 1 file | Yes |
| Test fixtures | `backend/tests/helpers/` (`files.py`, `hostile.py`, `fake_model.py`) | PDFs and images built in code during tests, including the hostile upload corpus (49 cases) | Generated at test time | Code only |
| Seeded example database | made by `backend/scripts/seed_synthetic_examples.py` | Copies recorded DEV results into a scratch database for screenshots and Playwright | Generated on demand | No |

## 2. Provenance and generation

- **Generator:** `eval/generator/` (`build.py`, `facts.py`, `values.py`, `plant.py`, `templates.py`, `pdf.py`, `truth.py`). It writes PDFs with pypdf and Pillow; scanned pages are rendered images with deterministic noise.
- **Seed:** `20261117`. The same seed gives byte-identical files and ground truth (`backend/tests/test_eval_generator.py::test_output_does_not_depend_on_the_hash_seed`).
- **Versions:**
  - Generated on 2026-11-17 at commit `0433ad0` (gen-v1).
  - Rebuilt on 2026-11-18 at commit `a727796` (`gen-v2`, truth-v2) with the same seed. All 220 document files were byte-identical to gen-v1; only the 50 `truth.json` files changed (pre-registration §4 and §12, entry B1).
- **Manifest hash:** overall SHA-256 `ad7db9d0ec924702b94f2c752efab0537830c02e612da621974907d03a782c88` (`generator_tree_dirty: false`).
- **Ground truth** is computed from the generator's own typed values, never by running pipeline code. The oracle check reproduces F1 = 1.0 on dev (`eval/oracle.py`, `backend/tests/test_eval_oracle.py`).
- **Content:** each bundle is one shipment; dev bundles hold 3–6 documents (held-out averages 128 / 30 ≈ 4.3), each of 1–3 pages (commercial invoice, packing list, bill of lading; some also have a purchase order, delivery instruction or certificate). Thirteen categories are planted, each present in both splits; counts are in pre-registration §4:
  - clean;
  - line arithmetic, invoice total, cross-document quantity, weight and package counts, net above gross, currency, container, missing value, and reference or party;
  - near-miss;
  - format variation;
  - prompt injection;
  - scanned pages.
- **Layouts:** five template families per document type. Dev uses F1–F2 and held-out F3–F5. The prompt-injection wording differs between the splits.

## 3. Personal data and real-world content

- **No personal data.** There are no person names, signatures, e-mail addresses, phone numbers or ID numbers.
- **Party names** are built by combining invented first words ("Aster", "Bellwood", "Corvane", …), generic sector words ("Trading", "Components", …) and a legal suffix ("Ltd", "GmbH", …). A combination could match a real company by chance; none was chosen to.
- **Streets** are generic ("Harbour Road", "Canal Street").
- **Real-world identifiers:**
  - **Ports** are real place names; they are public geography, not personal data.
  - **Container owner prefixes** are real carrier codes (for example `MSCU`, `MAEU`). The serial numbers and check digits are generated, so a number matching a real container would be a coincidence.
  - **Currencies** are real ISO 4217 codes.
- **Products, quantities, prices, weights, dates and references** are random values from the seeded generator.

## 4. Licence

The datasets, the manifest and the recorded snapshot are project material under the repository's licence (MIT, `backend/pyproject.toml`). They contain no third-party content: the PDFs are generated, fonts in the PDFs are the standard PDF base fonts (Helvetica, Courier), and there are no images except the generated scans.

## 5. Use with the model API

- **What was sent:** only these synthetic documents (and the three synthetic feasibility pages) were ever sent to the Gemini API free tier. Google may use free-tier inputs to improve its products, and human reviewers may read them.
- **What was cached:** responses are cached locally by document hash, page, model, verified version, prompt and schema version (AC-79). The cache is not committed.
- **The model:** one model, `gemini-3.5-flash-lite`, for every reported run; versions are recorded per call (`docs/evaluation/heldout-report.md`).

## 6. How the held-out split was protected and used once

1. **Before any model run:** the split, manifest and hashes were committed (`eval/datasets/manifest.json`).
2. **Not inspected during development:**
   - Held-out files were not opened or inspected during prompt, baseline or scorer development (pre-registration §4).
   - The runner and scorer refuse held-out data without the full manifest hash and an explicit unlock (`backend/tests/test_eval_guard.py::test_heldout_refused_without_full_manifest_hash`, `backend/tests/test_prereg_freeze.py::test_scorer_reads_heldout_only_with_the_unlock`).
3. **Frozen beforehand:** the pre-registration (prompts, schemas, tolerances, tables, baseline, bootstrap seed) was frozen and tagged before the run (`prereg-freeze-v1`, then `prereg-freeze-v1.1` with one logged descriptive deviation). The tags are never moved (CLAUDE.md rule 14), and `backend/tests/test_prereg_freeze.py` checks that every file in each tagged commit hashes as recorded.
4. **Run once:** the held-out set was run once, on 2026-11-30 (`heldout-1`, commit `352dbbc`, clean tree), all arms in one session with no resume, and scored once with the frozen scorer (`docs/evaluation/heldout-report.md`, `docs/evaluation/run-log.md`). It is never re-run. A bug found later is handled under pre-registration §16 item 8 (fixed with a test, logged, both results reported).
5. **After scoring:** two uses were approved explicitly.
   - A counts-only input diagnostic of arm B, with no held-out content read (`docs/evaluation/heldout-b-diagnostic.md`, `eval/diagnostics/heldout_b_counts.py`).
   - Four held-out bundles (`ho-04`, `ho-09`, `ho-11`, `ho-20`) shown in the recorded demo from the run's own recorded outputs.
6. **Known limitation:** the same author wrote the generator, including the held-out families (F3–F5), and the prompts and baseline. So the held-out layouts were known in principle, even though no held-out bundle was inspected (pre-registration §17, threats to validity).

## 7. Recorded demo data

- **Sources:** the exporter reads two recorded runs, both arm A.
  - **Dev:** `dev-02` and `dev-08`, from `dev-pass-3`.
  - **Held-out:** `ho-04`, `ho-09`, `ho-11` and `ho-20`, from `heldout-1`.
- **Read-only:** it reads the run databases through the app's own read endpoints and writes a static snapshot. It calls no model and invents or edits no value (ADR 0042).
- **What the manifest records:** for every document, its SHA-256, the cache keys of the responses it used, the model versions, the prompt versions, the run commit, the dataset manifest hash, `as_of` and the exporter's own SHA-256 (`frontend/recorded/public/recorded/manifest.json`; AC-50).
- **Determinism:** re-exporting unchanged inputs is byte-identical (`backend/tests/test_export_recorded_demo.py::test_reexporting_unchanged_inputs_is_byte_identical`).
- **Labelling:** every screen is labelled "Recorded", and DEV and held-out bundles are named as such.
