# ADR 0007 — Text extraction and OCR strategy

**Status:** Superseded by ADR 0026 (2026-11-16; switch to the Gemini API free tier). Kept for history.

## Context
PDFs with a text layer can be read deterministically. Scanned PDFs and PNG/JPEG images need OCR. CLAUDE.md: use Mistral OCR through the adapter if the plan includes it; otherwise Tesseract, allowed as a non-generative OCR engine. No local LLMs or generative models.

## Decision (proposed)
1. **Text layer first:** `pypdf` extracts per-page text (pure Python, BSD; PyMuPDF is excluded as AGPL). A page counts as "has text layer" if it yields at least a configurable minimum of non-whitespace characters *(default 20)*.
2. **OCR for pages without a text layer and for images:** an `OcrProvider` Protocol with:
   - `MistralOcrProvider`: preferred, if the free plan includes Mistral OCR. Called through the same throttle, budget and audit path as other model calls; output must be per page.
   - `TesseractOcrProvider`: fallback, invoked as an external process with a timeout. Requires a `brew install tesseract` (approval needed; size estimate 100–150 MB, a guess).
3. OCR text is cached per (document hash, page, OCR provider, version). The deterministic baseline reuses the same cached text (see pre-registration).
4. The OCR provider and version are recorded on every page and every field derived from it.

## Open facts (to confirm before Accepted)
1. Whether Mistral OCR is available on the free plan, its dated model identifier, and whether it costs anything.
2. Its rate limits and per-request page or size limits.
3. Whether its output preserves page boundaries (needed for page-scoped provenance).
4. Whether it accepts PDF and PNG/JPEG directly, and how files are transmitted (upload vs inline).
5. If Tesseract is used: installed version, language data size, and memory use on 8 GB.

## Alternatives considered
- **Vision-capable chat model reading images directly:** mixes OCR with extraction and weakens excerpt verification. Not preferred.
- **Local OCR models other than Tesseract (deep-learning OCR stacks):** heavy on 8 GB, and closer to the "no local models" line.
- **No image support in v1:** cuts declared scope.

## Consequences
- Provenance stays page-scoped in both paths.
- The eval must report results separately for text-layer vs OCR pages.
- Until the facts are confirmed, Phase 3 implements the text-layer path and the OCR Protocol with a fake, and stops for a decision before wiring a real OCR provider.
