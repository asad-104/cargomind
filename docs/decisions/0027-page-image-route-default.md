# ADR 0027 — Page image is the default route for pages without a text layer

**Status:** Accepted (2026-11-16)
**Supersedes in part:** ADR 0026 §8, which left the choice between route (a) and route (b) open as configuration. The two routes themselves are unchanged.

## Context
ADR 0026 §8 defined two page-scoped routes for image pages and scanned PDF pages:
- **(a)** Tesseract OCR text is sent to the text extraction prompt.
- **(b)** The rendered page image is sent to the model.

The live feasibility test on 2026-11-16 ([report](../evaluation/feasibility-2026-11-16.md); synthetic noisy packing-list scan, Gemini 3.5 Flash Lite, 3 runs per route) found:
- **Route (a):** 24/27 correct, and all 27/27 excerpts verified. The 3 wrong values were line descriptions that Tesseract had misread (`M8.`, `40mm`, `25mm`). The model copied the OCR text faithfully, so the wrong values **passed excerpt verification**: they would have looked trustworthy to a reviewer.
- **Route (b):** 27/27 correct, with 23/27 excerpts verified. The 4 unverified excerpts are values the model read correctly from the image but Tesseract misread. Those fields are marked `uncertain` and go to review.

## Decision
1. **Route (b), the page image, is the default** (`PAGE_IMAGE_ROUTE=image`) for every page without a usable text layer.
2. **Tesseract text is used only to verify excerpts** on those pages. It is stored in `document_pages` (source `ocr`) as the independent text. A value whose excerpt Tesseract cannot confirm stays `uncertain` (ADR 0009). It is never verified against the model's own transcription.
3. **Route (a) stays available** behind configuration (`PAGE_IMAGE_ROUTE=tesseract`), for comparison and for cases where sending images is not wanted.
4. Text-layer pages are unchanged: pypdf text goes to the text prompt.

## Reason
**Silent errors are worse than extra review.** Under route (a), an OCR error becomes a confident, verified, wrong value, because the excerpt check compares the model's answer with the same OCR text the model was given. Under route (b), the model and Tesseract read the page independently, so when they disagree the field is flagged `uncertain` and a person checks it.

## Consequences
- **More image tokens per scanned page.** Flash Lite counted 1,092 image tokens for a 1241×902 px page, compared with about 434 tokens for the OCR text. This is well within the free-tier input TPM.
- **More uncertain fields** on noisy scans: 4/27 in the feasibility test. This is intended.
- **Tesseract is still needed for verification.** Without it, route (b) fields are "not independently verifiable" and uncertain; the job does not pause (unchanged from ADR 0026).
- This is based on one synthetic page, a small sample. The Phase 4 evaluation measures both routes on the dev set before the pre-registration is frozen, and the evidence for this default is re-checked then.
