# Held-out arm B: input diagnostic (counts only)

> **Purpose.** Before any claim is made from the held-out result (`heldout-report.md`), this check tests whether arm B's F1 of 0.018 is:
> - **a genuine generalisation failure:** B had valid text but its rules didn't fire; or
> - **a run defect:** B never received valid text.
>
> **Run date:** 2026-11-30, after the single scoring. Nothing was re-run, re-scored, fixed or changed. The held-out run directory, the page-text cache and every frozen file are untouched.
>
> **What was read and printed.**
> - **Printed:** numbers and fixed labels only. No value, excerpt, document text or file name of any held-out document was printed or written here.
> - **Read by the counting script** (in memory, never printed):
>   - the held-out `truth.json` files: the document list, document types and truth values, used for the presence counts in §1;
>   - the cached page text B read.
> - **Compared with:** dev pass 3 (`eval/runs/dev-pass-3`, commit `ef8b278`). The held-out run is `eval/runs/heldout-1`, commit `352dbbc`.

## Conclusion

**B received valid text input on held-out. The result is a genuine generalisation failure of B's dev-written labels, not a run defect.**
- **Its pages were complete:**
  - Every held-out page had text: 141 of 141, none empty.
  - Character counts are in the same range as dev.
  - Every truth value on a text-layer page appears verbatim in the text B received: 3,681 of 3,681.
- **It classified correctly:** all 128 documents, so the right schemas were applied.
- **Its rules didn't fire:**
  - **Label anchors:** B's labels occur on held-out pages 8.7% of the time (95 of 1,097 attempts), against 90.9% on dev.
  - **Tables and containers:** table headers and container labels never occur (0 of 93; 0 of 109).
  - **Format-shaped tokens are still present:** container-number-shaped tokens appear as often as there are true container numbers (180 of 180). B extracts them only after a dev label, and none of those labels appear in the held-out families.

**No protocol action is required.** No defect was found, so §16 item 8 (fix, log, report both results) doesn't apply.

## 1. Text B received, per page

| | Dev pass 3 | Held-out |
|---|---|---|
| Documents / pages | 92 / 101 | 128 / 141 |
| Text-layer pages: characters | n = 93; min 250, median 599, max 1,109; **0 empty** | n = 134; min 304, median 589, max 1,177; **0 empty** |
| OCR pages: characters | n = 8; min 295, median 595.5, max 902; **0 empty** | n = 7; min 332, median 659, max 675; **0 empty** |
| Pages with source `unavailable` | 0 | 0 |
| Generator's own page text: characters | min 258, median 626, max 1,185 | min 307, median 638, max 1,237 |
| Characters received / generator characters | 62,493 / 64,233 = 97.3% | 83,102 / 88,165 = 94.3% |
| Truth values found verbatim on text-layer pages* | 2,152 / 2,152 = **100%** | 3,681 / 3,681 = **100%** |
| Truth values found verbatim on OCR pages* | 175 / 223 = 78.5% | 156 / 190 = 82.1% |

\* **Matching:** case and spacing are ignored. Each truth value is looked up on the page the truth cites.

**Reading.**
- The text layer delivered every held-out truth value verbatim.
- OCR quality on held-out scans was slightly better than on dev.
- The received-to-generator character ratio is lower on held-out (94.3% vs 97.3%). It is still in the same range, and it costs no truth value on text-layer pages, so it reflects layout whitespace, not missing content.

## 2. Order and input path

- **B ran first, alone, and depended on nothing A produces.**
  - The runner order is B, A, A−V, A−R, A−P, C (`LIVE_ORDER` / `HELDOUT_ARMS` in `eval/runner.py`).
  - B's workspace events span 10:50:55.86–10:50:56.56 UTC. A's first event is at 10:50:56.76.
  - Dev pass 3 shows the same order: B 08:43:37–08:43:39, A from 08:43:39.39.
  - B's only inputs are the bundle PDFs, the bundle's document list and the shared page-text cache. It has no model calls and opens only its own workspace.
- **Same code path as dev.**
  - `run_baseline` calls `baseline.bundle_inputs`, which calls `PageText.read`, which uses the production `PipelineHandler._read_pages`.
  - `eval/baseline.py`, `eval/pagetext.py`, `eval/workspace.py`, the text adapters, `services/processing.py`, the classifier and the schemas have **no diff** between `ef8b278` (dev pass 3) and `352dbbc` (held-out).
  - In `eval/arms.py`, the only change B sees is `EVAL_FROZEN_SETTINGS`. It pins the values dev pass 3 already used (text threshold 20, render DPI 150, route `image`), as the held-out run record shows. The route only matters when Tesseract is unavailable, and no page had source `unavailable`.
- **Same text source as dev, both from the shared cache.**
  - All 220 cache entries (92 dev + 128 held-out documents) were written on 2026-11-17, by the Phase 4a `--estimate` step through the same `PageText.read`. No page-text code has changed since that commit (`git diff e334154 352dbbc`).
  - B's runs added no cache entries.
  - The cache key (file SHA-256 plus Tesseract version) matched for every document: 0 cache misses in either split.
- **The replay reproduces the run exactly.** Re-running B's extraction functions on the cached text gives exactly the number of fields stored in B's run databases:
  - **Dev:** 2,426.
  - **Held-out:** 134 = 52 scalar values + 41 party names + 41 party addresses.
  - So the counts below describe what B actually ran on.

## 3. B's rule families: attempted vs matched

An **attempt** is a page where B's schema for the classified document type contains that field family. **Label found** means one of B's dev labels occurs on the page. **Extracted** means B produced a value. Classification was correct for every document in both splits (dev 92 of 92, held-out 128 of 128, none `other_unknown`), so counting under the true type gives the same numbers.

| Rule family | Dev: attempted / label found / extracted | Held-out: attempted / label found / extracted |
|---|---|---|
| Label-anchored scalars (numbers, dates, currency, places, totals, weights) | 759 / 690 (90.9%) / 677 (89.2%) | 1,097 / **95 (8.7%)** / **52 (4.7%)** |
| Party blocks (shipper, consignee) | 188 / 168 (89.4%) / 168 (89.4%) | 273 / **41 (15.0%)** / **41 (15.0%)** |
| Container numbers (label line + ISO token) | 81 / 74 (91.4%) / 74 (91.4%) | 109 / **0** / **0** |
| Line-item tables (header line + rows) | 61 / 58 (95.1%) / 58 pages, 1,274 cells | 93 / **0** / **0** |
| **Fields per document, in B's run database** | median 22.5 (min 5, max 150); 0 documents with none | median **1** (min 0, max 4); **52 of 128** with none |

**Format probes.** These check whether layout-independent tokens are in the text, whatever the labels. They are not B rules: B has no unanchored date or currency rule, and it uses its container-token pattern only on a container-label line.

| Probe | Dev | Held-out |
|---|---|---|
| Container-number-shaped tokens anywhere / true container values | 139 / 139 | 180 / 180 |
| Pages with a container-shaped token | 74 of 101 | 99 of 141 |
| Pages with a date-shaped token | 32 of 101 (32%) | 50 of 141 (35%) |
| Pages with an ISO currency code | 32 of 101 (32%) | 48 of 141 (34%) |

**Reading.**
- The tokens B would need are present in held-out text at the same rates as in dev.
- What is missing is B's anchors: dev labels such as "Container No.:" or "Gross Weight:", and dev table headers.
- This matches the restriction recorded in `docs/evaluation/baseline-effort.md`: B's vocabulary was written from dev families F1–F2 only, while held-out uses F3–F5. No held-out label text was looked at to establish this; only match counts were taken.

## 4. Answer

| Question | Answer |
|---|---|
| Did B receive valid text on held-out? | **Yes.** Every page had text; no page was unavailable; every truth value on text-layer pages was present verbatim. |
| Did B run before A, independently of it? | **Yes.** B ran first, finished before A's first event, and has no input from A. |
| Was B's input path identical to dev? | **Yes.** It's the same code with no diff, the same pinned settings and the same shared cache, built by the same code on the same day, with no misses. |
| Where does B fail? | **At the label and table anchors:** 8.7% of label attempts and 0% of table and container attempts match, against about 90% on dev. |
| Run defect or generalisation failure? | **Genuine generalisation failure.** No defect; nothing to log under §16 item 8. |

The interpretation in `heldout-report.md` stands unchanged. The decisive A − B margin measures robustness to unseen layouts against a baseline written for the dev layouts. It doesn't compare A with a baseline adapted to the held-out layouts.

## Method (reproducible)

Every figure in this document comes from [`eval/diagnostics/heldout_b_counts.py`](../../eval/diagnostics/heldout_b_counts.py). Run it from the repository root:

```
PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.diagnostics.heldout_b_counts \
    --heldout-manifest-sha256 <full manifest hash>
```

- **Output:** one row per key, with columns `dev-pass-3` and `heldout-1`.
- **Mapping to this document:** the keys map one to one onto the tables above. For example, `label.label_found` gives the "label found" column, `truth_values_found_in_text_layer_text` gives the verbatim-presence row, and `b_fields_per_document.*` gives the fields-per-document row.
- **Test:** `backend/tests/test_heldout_b_counts.py`, on dev bundles only, checks that the output is fixed keys and numbers, with no value, page-text line or file name. It also checks that held-out stays locked without the unlock.
- **Script added:** 2026-11-30, after this document was first committed. The same counts were printed by its uncommitted first version.

The script does the following:
- **Page text:** reads each document's cached page text by the same key as `PageText.read`. It runs no OCR and writes nothing.
- **B's code:** imports the frozen `eval/baseline.py` unchanged. It calls `classify_document`, `clean_line`, `_scalar`, `_party`, `_containers`, `_header` and `_lines`, and `flex` for the label-found counts.
- **Output:** opens the B run databases read-only and prints counts only.
- **Cost:** no model call, no network request, no change to any file other than this one.
