# ADR 0038 — Document Inspection: server-rendered pages and located evidence boxes

**Status:** Accepted (2026-11-19)
**Supersedes in part:** ADR 0017, "The PDF preview uses pdf.js in the browser"; spec AC-68 (revised).

## Context
Document Inspection must show the page and highlight where each field's evidence is. pdf.js would add a large frontend dependency. It would also give a second PDF parser in the browser that differs from the sandboxed one the pipeline uses, and it would still not cover image uploads or scanned pages.

## Decision
1. **Rendering.** Pages are rendered on the server for PDFs and images alike, by the existing sandboxed renderer (pypdfium2 or Pillow, with the same timeout and memory cap). They are served as PNGs at fixed widths (800, 1200, 1600 and 2400 px). The UI picks the smallest width that is sharp at the current zoom and pixel ratio.
2. **Cache.** Rendered pages are kept in a bounded in-memory LRU, never written to disk, and looked up through the document on every request. This is the same rule as thumbnails (ADR 0033), so deleting a shipment leaves nothing behind.
3. **Evidence boxes.** These come only from positioned text taken from the page itself:
   - **Text-layer pages:** the PDF's character boxes, read in the sandbox.
   - **OCR pages:** Tesseract word boxes (`tsv`) on the same page image the pipeline used, run under the same limits as OCR.

   The verified excerpt is matched with the pipeline's normalization (NFKC and case folding), with whitespace ignored. Spaces are not part of the positioned text, so ignoring them cannot match characters that are not on the page.
4. **Never invent a box.** Boxes are unions of matched glyph boxes. With no verified excerpt, no independent page text or no match, the response has no boxes and a reason, and the UI shows the excerpt in a page-text view instead.
5. **Duplicates.** When an excerpt occurs more than once on its page, all occurrences are returned and the UI says so. The pipeline's own check cannot tell which occurrence the model read either.
6. **Isolation.** These are new read-only modules (`services/inspection*.py`, `services/evidence_match.py`), and no pipeline or evaluation code imports them.

## Consequences
- **No new dependency.** No new frontend dependency.
- **Accuracy limit.** Highlight accuracy on OCR pages is limited by Tesseract's word boxes. A partial word in an excerpt highlights the whole word.
- **Seeded coverage.** On the seeded DEV data (dev pass 2 recorded results), every verified excerpt was located: 291 fields on text-layer pages and 104 on OCR pages. The 30 unverified excerpts get no box.
