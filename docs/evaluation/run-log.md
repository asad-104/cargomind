# Evaluation run log (not frozen)

This log covers the evaluation run harness and the checks around runs, after the pre-registration freeze. It is **not** a frozen file. The frozen pre-registration (`docs/evaluation/preregistration.md`, tags `prereg-freeze-v1` and `prereg-freeze-v1.1`) and its §12 deviation log stay the record for anything that changes a frozen file.

| Date | Entry | Commit |
|---|---|---|
| 2026-11-19 | `.env` check: the dev passes ran the frozen page route and DPI | — (investigation only) |
| 2026-11-19 | Deviation 1: scanned-page counts in §4 corrected | `23955fb`, tag `prereg-freeze-v1.1` |
| 2026-11-19 | Held-out run mode and per-arm route and DPI in run records (harness) | `f519af7` |
| 2026-11-30 | The single held-out run (`heldout-1`) and its one scoring | report: see below |
| 2026-11-30 | Counts-only diagnostic of arm B's held-out input: valid input, a genuine generalisation failure | `0641411`; script below |
| 2026-11-30 | Post-run procedure: freeze marked complete; protection changed to a historical check | below |

## 2026-11-19 — `.env` check

**Question.** Did a local `.env` setting change what dev passes 1–3 ran, compared with the frozen configuration?

**`.env` values, as reported by the user** (the file was not opened):
- `PAGE_IMAGE_ROUTE=tesseract` (app default and frozen value: `image`)
- `RENDER_DPI=150` (default and frozen: 150)
- `MODEL_TEMPERATURE=0`
- `MODEL_MAX_OUTPUT_TOKENS=8192`
- `MODEL_TIMEOUT_SECONDS=120`

**Variable names that can override these settings** (from `backend/src/cargomind/config.py`; no prefix, matched case-insensitively):
- `RENDER_DPI`, `MIN_TEXT_LAYER_CHARS`
- `BUDGET_HARD_CAP_PER_DOCUMENT`, `BUDGET_ATTEMPTS_PER_PAGE`, `BUDGET_CLASSIFICATION_CALLS_PER_DOCUMENT`
- `PAGE_IMAGE_ROUTE`
- `GEMINI_PRIMARY_THINKING`, `GEMINI_FALLBACK_THINKING`, `GEMINI_SECOND_ARM_THINKING`
- `MODEL_TEMPERATURE`, `MODEL_MAX_OUTPUT_TOKENS`, `MODEL_TIMEOUT_SECONDS`
- `VALIDATION_LINE_TOLERANCE`, `VALIDATION_TOTAL_TOLERANCE_PER_LINE`, `RECONCILIATION_WEIGHT_RELATIVE_TOLERANCE`

**Finding: the dev passes ran the frozen route and DPI.**
- **Why `.env` didn't apply.** Since the first runner commit (`26692b2`), the arm code has passed the page route explicitly when it opens an arm's workspace (A: `"image"`; A−P: `"image"`; G: `"tesseract"`), and that replaces the environment value. The same code is in the commits behind all three passes (`4c9b9a3`, `74dc6b7`, `ef8b278`).
- **Evidence from the dev run databases.** The dev split has 8 pages without a text layer, in 6 documents across 4 bundles (dev-07, dev-08, dev-16, dev-20). Every extraction call on them in A used the image prompt, and every whole-document request on those documents in A−P used the whole-image prompt:

  | Pass | Arm | Calls on those pages or documents | Text prompts used on them | Input tokens per successful call |
  |---|---|---|---|---|
  | 1 | A | 10 × `extract-image-v1` | 0 | 1,263–1,264 |
  | 1 | A−P | 9 × `extract-whole-image-v1` | 0 | 1,270 / 2,372 |
  | 2 | A | 12 × `extract-image-v2` | 0 | 1,348–1,349 |
  | 2 | A−P | 11 × `extract-whole-image-v2` | 0 | 1,355 / 2,457 |
  | 3 | A | 9 × `extract-image-v2` | 0 | 1,348–1,349 |
  | 3 | A−P | 6 × `extract-whole-image-v2` | 0 | 1,355 / 2,457 |

  The token counts are nearly constant per page and double for 2-page documents, whatever the OCR text length. That is the signature of image input.
- **The other arms make no page calls.** A−V and C reuse A's results. A−R reads A's cached first attempts under both prompt versions. B reads Tesseract text by design; there, the route matters only when Tesseract is unavailable, and it was available for all 8 pages.
- **Render DPI was not recorded** in any dev run. The environment value and the default were both 150.
- **Conclusion:** no arm, page or bundle is affected, and no deviation is needed for the route or the DPI.

**Side findings:**
1. **§4 scanned-page counts were wrong** (dev 5, held-out 10). They were corrected as deviation 1 in pre-registration §12: dev 8, held-out 7 (counts only), with tag `prereg-freeze-v1.1`. Descriptive only; no rule, metric or result is affected.
2. **The run record stored a fixed label.** It wrote `page_image_route_A: "image"` as a constant, not the value used. Since `f519af7`, run records store what each arm actually used (below).
3. **The app's own route.** The running app followed `PAGE_IMAGE_ROUTE=tesseract`, against ADR 0027's default. The user set `PAGE_IMAGE_ROUTE=image` (app only) on 2026-11-19.

## 2026-11-19 — Held-out run mode (harness addition, `f519af7`)

Added to `eval/runner.py`, which is not frozen. The run calls the frozen arm functions in `eval/arms.py` unchanged. No frozen file changed, so this is a harness addition, not a deviation (pre-registration §16, item 9).

- **Command (Phase 7 only, after approval):**
  ```
  PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.runner --live-heldout \
      --heldout-manifest-sha256 <full manifest hash> --confirm-single-heldout-run
  ```
- **Refusals, checked before any adapter is built:**
  - no confirmation flag;
  - a missing or wrong manifest hash;
  - a run directory (`eval/runs/heldout-1`) whose arms are all complete. An unfinished run is resumed from its directory and cache; that is not a re-run.
  - a configured primary model other than the frozen one (`check_frozen_model`).
- **Version check.** There is one models.list request, then the listed-version check for the primary. On any mismatch the run stops before any generation request and writes `status.json` with the reason.
- **Caps (§16), fixed in code:** primary 420 requests and 1,200,000 input tokens; Gemma 0; fallback 0. The remaining estimate is checked against the caps before models.list is called.
- **Arms:** B, A, A−V, A−R, A−P and C. G is not run.
- **No held-out content or score is printed.** Progress lines show only "<arm> n/30 bundles done", pauses and usage. Arm completion lines show only state and bundle count. Outputs go to the run directory.
- **Scoring** runs once afterwards with the frozen scorer: `python -m eval.report --run-id heldout-1 --split heldout --heldout-manifest-sha256 <hash> --out <file>`.
- **Run records** (`run-N.json`, in `--live-dev` too) now store:
  - the base settings: route, DPI, text threshold and budgets;
  - the route passed to each model arm;
  - every workspace each arm opened, with its route, DPI and text threshold;
  - the route measured from the run databases: prompts on pages without a text layer, and A−P requests by prompt.
- **Tests:** `backend/tests/test_eval_heldout_mode.py`, end to end with the truth-answering fake model on dev bundles dev-02 and dev-08 only. They cover every arm completing, quiet output, the caps, the recorded route and DPI, frozen scoring afterwards, the version-mismatch stop with no generation request, the estimate-over-cap stop before models.list, and the refusals. No held-out file is opened in these tests.

## Post-run procedure (after the held-out run, Phase 7)

1. **Score once.** Score the held-out run with the frozen scorer, using the command above. Commit the report JSON and the written results as they are, with every deviation from §12 listed next to the results.
2. **Mark the freeze complete.** Add a dated entry here: the run ID, the commit of the scored report, the tag in force (`prereg-freeze-v1.1`, or a later amendment), and the scorer's output hash.
3. **Change the protection to a historical check.** In one logged change:
   - **Freeze test:** `backend/tests/test_prereg_freeze.py` checks the frozen files' hashes as they are in the tagged commit (`git show <tag>:<path>`), not the working tree. Later application work on files such as `services/processing.py` or the Gemini adapter is then no longer blocked, while the frozen versions stay provable.
   - **CLAUDE.md rule 14:** reworded to "the files in the tagged freeze commit are the frozen record; they are never changed in that commit or its tags. Later changes to those paths are ordinary work and do not alter the evaluation."
   - **Re-scoring:** any later re-scoring of the held-out run must use the tagged files, checked out from the tag.
4. **Log that change itself.** Record the date, the commit, and the fact that it doesn't affect the scored results, both here and as a dated note in pre-registration §12. That note is itself a logged change to a frozen file.
5. **Never re-run the held-out set** after scoring. A bug found later is handled under §16, item 8: fixed with a test, logged, and both results reported.

## 2026-11-30 — The single held-out run

- **Preconditions:**
  - `make check` passed at `352dbbc` (clean tree), including `test_prereg_freeze.py` (7 passed).
  - Freeze tags: `prereg-freeze-v1` at `b36ef4d`; `prereg-freeze-v1.1` at `23955fb`.
- **Command:** `--live-heldout` with the full manifest hash and `--confirm-single-heldout-run`.
- **Version check:** the models.list version `3.5-flash-lite-07-2026` matched before any generation request.
- **Arms:** B, A, A−V, A−R, A−P and C each completed 30 of 30 bundles in one session, with no resume and no pause.
- **Usage:** 300 of 420 primary requests and 422,204 of 1,200,000 input tokens; Gemma 0, fallback 0; 0 HTTP 5xx; 1 HTTP 429, recovered.
- **Output during the run:** progress counts and usage only; no score was printed.
- **Scoring:** run once with the frozen scorer, `eval.report --split heldout`. The output is `docs/evaluation/heldout-1.json`, SHA-256 `955c15653d72dc776eccd539c18d33b30c827cceb03608bb8a58e1c24b0e7dcb`.
- **Report:** `docs/evaluation/heldout-report.md`.
- **Outcome:** A beats B under the decision rule. F1(A) − F1(B) = +0.848, 95% CI +0.727 to +0.953. B collapsed on the unseen layouts (F1 0.018).
- **Not started:** the post-run unfreeze procedure (above) waits for explicit go-ahead.

## 2026-11-30 — Arm B input diagnostic (after scoring)

- **What:** a counts-only check of whether B received valid page text on held-out (`docs/evaluation/heldout-b-diagnostic.md`, commit `0641411`).
- **Finding:** B received valid text and ran on the same input path as dev. It is a genuine generalisation failure of B's dev-written labels, not a run defect.
- **Consequences:** nothing was re-run or changed, and §16 item 8 doesn't apply.
- **Reproducing it:** `eval/diagnostics/heldout_b_counts.py` reproduces every figure. It prints numbers only, tested in `backend/tests/test_heldout_b_counts.py`.
- **Report:** a threat-to-validity paragraph was added to `heldout-report.md`: B is label-anchored by design, and no layout-independent deterministic baseline was tested.

## 2026-11-30 — Post-run procedure

Steps 1–4 of the procedure above, done in one logged change. Step 5 stays in force.

1. **Scored once:** `heldout-1` was scored with the frozen scorer, as the 2026-11-30 run entry records.
2. **Freeze marked complete:**
   - **Run ID:** `heldout-1`.
   - **Scored report commit:** `22fb110`.
   - **Tag in force:** `prereg-freeze-v1.1` (commit `23955fb`; `prereg-freeze-v1` at `b36ef4d` before it).
   - **Scorer output:** `docs/evaluation/heldout-1.json`, SHA-256 `955c15653d72dc776eccd539c18d33b30c827cceb03608bb8a58e1c24b0e7dcb`.
   - **Frozen files unchanged at the run:** none of the frozen files differed between the tag and the run's commit (`git diff prereg-freeze-v1.1 352dbbc` over the §18 paths is empty).
3. **Protection changed to a historical check:**
   - **Freeze test** (`backend/tests/test_prereg_freeze.py`). It now checks four things:
     - each freeze tag still points at its recorded commit;
     - every file listed in §18 of each tagged commit hashes as recorded there, read with `git show <commit>:<path>`;
     - the pre-registration's own hash at each tag;
     - the §12 deviation rows at `prereg-freeze-v1.1` are still the first rows of the working tree's log (append-only).

     The settings, model and held-out-lock tests are unchanged. Later work on these paths, for example `services/processing.py` or the Gemini adapter, no longer fails the check.
   - **CI:** the backend job checks out with `fetch-depth: 0`, so the history and the tags the test reads are present.
   - **CLAUDE.md rule 14:** reworded. The files in the tagged freeze commit are the frozen record and are never changed in that commit or its tags. Later changes to those paths are ordinary work. Any re-scoring uses the tagged files, and the held-out set is never re-run.
4. **This change logged:**
   - here;
   - as a dated post-run note in pre-registration §12. That note is itself a working-tree change to a frozen path, which the historical check now allows.

   **Effect on the scored results: none.**
5. **Standing rule:** never re-run the held-out set. A bug found later is handled under §16, item 8.

**Publishing:** the tags must be pushed with the repository (`git push --tags`, after approval), or the freeze test fails in CI.
