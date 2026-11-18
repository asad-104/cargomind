# Deterministic baseline (arm B): development effort record

Pre-registration §11 ("baseline strength depends on regex effort") asks for the effort spent on the baseline to be documented before the held-out run. This record covers `eval/baseline.py`, version `baseline-v1`.

## Rules

- **Development data:** dev bundles only (template families F1 and F2). Held-out families F3–F5 were never used to write or tune a rule. Labels and wording that exist only in held-out templates were deliberately left out, even though the same author wrote those templates.
- **Input:** the same page text as arm A. That is the text layer through the production sandboxed pypdf extraction; otherwise production Tesseract on the rendered page (`eval/pagetext.py`, which calls the production `PipelineHandler._read_pages`). B cannot read page images.
- **Document type:** the production rule classifier. An inconclusive result becomes `other_unknown`, and nothing is extracted. No model is called.
- **After extraction:** identical normalization, validation, reconciliation and exception generation to the other arms (`eval/workspace.py`).

## Size

`baseline.rule_count()` = **92 patterns**:

| Group | Count |
|---|---|
| Scalar field labels | 37 |
| Party labels | 9 |
| Container labels | 2 |
| Value shapes | 17 |
| Container token pattern | 1 |
| Table column headers | 14 |
| Table parsing (numeric cell, unit attachment, row-number stripping) | 3 |
| OCR tolerances (junk symbols, dash variants, glued units, leading and trailing junk, flexible spaces, "." read as ",") | 8 |
| **Total** | **92** |

## Development log

Times are UTC, from `date -u` on the development machine. The baseline was written by an AI coding assistant in one session, so wall-clock time understates the effort a person would need. The iteration count and rule count are the more useful measures.

| Step | Time | Change | Pooled dev F1 (TP/FP/FN) |
|---|---|---|---|
| Start | 2026-11-16 16:49:06 | Label tables, value shapes and the table parser written from the dev text of F1/F2 | — |
| 1 | — | First run. Scanned pages all returned one document's OCR text. This was a bug in the evaluation page-text helper, not in B: the per-job page-image cache was not cleared between documents. Fixed, with the cache cleared | 0.637 (65/69/5), invalid because of that bug |
| 2 | — | Rerun after the fix | 0.756 (68/42/2) |
| 3 | — | Generic OCR tolerance from dev scans: junk symbols, dash and quote variants, glued units, flexible label spacing and case, noise tokens in table headers and rows | 0.815 (66/26/4) |
| 4 | 2026-11-16 16:53:43 | Punctuation tolerance: label followed by "." or ":", "No," read for "No.", a colon between number and unit, trailing punctuation, spaces inside container numbers. Tuning stopped | **0.889 (68/15/2)** |

**Final dev result (baseline-v1):** all 17 text-layer-only dev bundles have F1 = 1.0, which is expected because the rules were written on these families.

Every remaining error is in the three dev bundles with scanned pages:

| Bundle | F1 | TP / FP / FN | Cause |
|---|---|---|---|
| dev-08 (clean) | 0.0 | 0 / 5 / 0 | OCR misread a party name |
| dev-16 | 0.62 | 4 / 3 / 2 | OCR misread digits and letters ("PQ-92239", split digits, "pes" for "pcs") |
| dev-20 | 0.59 | 5 / 7 / 0 | OCR noise in names and labels |

Tuning stopped there. The remaining errors come from OCR misreading values, which a regex baseline cannot correct without guessing. B has not been run on held-out data; it runs once, with all arms, in Phase 7.

## Freeze

The baseline is frozen with the pre-registration (Phase 4c) as `eval/baseline.py` at the tagged commit. Any later change is a logged deviation.

## 2026-11-18: baseline-v2 (after dev pass 1)

One change, for fairness with the extraction schema (schema-v2, ADR 0034 B3): the party rule now emits `<party>.name` (the line after the label, as before) and `<party>.address` (up to two following lines, cut at a column boundary and stopping at another label). Only the name is reconciled. No other rule changed, and no rule was tuned to improve B's score. Written from dev families only, in about 15 minutes.
