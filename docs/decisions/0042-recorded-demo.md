# ADR 0042 — The recorded no-key demo: static API snapshots from recorded runs

**Status:** Accepted (2026-12-01)

## Context
- **What spec AC-48 to AC-50 ask for:** a recorded mode, for a demo that needs no API key.
  - It makes no request to `/api/v1` or to any model provider.
  - Every screen is labelled, and write actions are disabled with an explanation.
  - Its data comes only from cached real evaluation outputs, with the source cache keys and model versions recorded.
- **Hosting:** the demo is to be hosted on GitHub Pages later, after approval; this phase only builds it. Pages serves static files under a repository base path and has no server-side routing.
- **Held-out data:** the held-out run is complete and scored (`docs/evaluation/run-log.md`, 2026-11-30), so its synthetic documents may now be shown.

## Decision
1. **Snapshots of the real API, not a second implementation.**
   - **Export:** `backend/scripts/export_recorded_demo.py` (`make demo-export`) copies a few bundles from arm A of recorded runs into a scratch database: dev-02 and dev-08 from dev pass 3, and ho-04, ho-09, ho-11 and ho-20 from heldout-1. Rows and uploaded files are copied exactly as the run wrote them, plus one `synthetic_example_seeded` event per shipment.
   - **Capture:** the real FastAPI app then serves that database in-process, with no `.env`, no key, no worker and an empty usage ledger, so it makes no network request. Every GET the frontend makes for those shipments is saved as it answers: lists, details, evidence, history, page text, page images, thumbnails and exports.
2. **Filters.** Free-text search and filter combinations cannot all be saved in advance. So the full list of each filterable endpoint is saved per scope, and the recorded data source (`src/recorded/filters.ts`) applies the server's own filters.
   - **Mirroring the server:** each filter follows its endpoint, including which counts are taken before which filter.
   - **Checking it:** the export also saves 20 filtered answers from the real API as probes (`frontend/recorded/probes.json`, not published). `src/test/recorded.test.ts` checks that the recorded filters reproduce each probe exactly.
3. **Refusals.** The export refuses anything not from a recorded run:
   - **The run:** no run record, arm A incomplete, or the run made from a dirty tree.
   - **A bundle:** no recorded result in the run.
   - **A file:** a stored file that differs from its dataset file.
   - **A value:** any value without a successful recorded model call for the same document, page, provider, model, version and prompt version; any human-reviewed value; or a review action or fixture event in the source.
4. **Provenance.** `manifest.json` (published) records:
   - the generator, the repository commit and whether the code was uncommitted;
   - each source run's record (commit, dataset manifest hash, models);
   - each bundle's documents with their SHA-256, response-cache keys, returned model versions and prompt versions.

   Settings shows it under "Recorded demo".
5. **Recorded build.** `vite build --mode recorded` (`make demo-build`) sets `VITE_RECORDED`, the base path `DEMO_BASE` (default `/cargomind/`), the public directory `recorded/public` and the output directory `dist-recorded/`.
   - **Data layer:** `api()` answers reads from the snapshots. A write fails before any request is made (`recorded_read_only`). A read that was not recorded shows the screen's error state (`not_recorded`).
   - **Images and polling:** `<img>` URLs go through `apiUrl()`. Page images use the nearest recorded width (1600). Polling is off.
   - **Routing:** the router uses the base path. `scripts/finish-recorded.mjs` copies `index.html` to `404.html`, so a deep link works on Pages, and adds `.nojekyll`.
6. **Labels and disabled writes** (AC-49):
   - **Label:** a "Recorded demo" badge (dot plus text) sits in the toolbar of every screen and links to the provenance section. The sidebar footer reads "Recorded demo · read-only", and Home's status line says no model is called.
   - **Disabled writes, each with the same one-line explanation:** creating or editing a shipment, uploading, confirming or correcting a field, exception actions and approval. Opening a form or a dialog is still possible; it is a read.
   - **Keyboard shortcuts** for writes show the explanation instead.
   - **Usage** says that no model is called; there is no usage to show.
7. **Tests.** `make demo-test` builds the demo and runs `tests/recorded/demo.spec.ts` against `vite preview` under the Pages base path, with no backend. It checks that:
   - across 13 screens, no request leaves the static site, goes to `/api` or reaches a model provider;
   - the label is on every screen;
   - writes are disabled with the explanation, and no non-GET request is ever made;
   - a deep link works;
   - CLS is 0 on five screens in both themes;
   - the light and dark screenshots match their baselines, with relative times masked.

## Consequences
- **Committed snapshot.** The snapshot is committed (about 16 MB, mostly scanned page images), so `make demo-build` works from a clean clone. `eval/runs` stays git-ignored and is needed only to re-export.
- **Re-exporting** replaces only a directory the script wrote. It changes no recorded evaluation result and no tagged file.
- **Scope of the demo.** It shows six shipments. Other paths show the "not part of the recorded demo" error state, and none is linked from the demo's screens.
- **Deployment.** Publishing to GitHub Pages is not done. It needs approval (CLAUDE.md rule 3).
