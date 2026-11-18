# ADR 0033 — Imagery: the product is the image

**Status:** Accepted (2026-11-18)

## Context
Home needed imagery that is honest. That rules out stock photos, AI-generated or 3D decorative art, and third-party images. Every image must be the product itself, built from our own components and real data.

## Decision
1. **Hero product shot.** A framed, theme-aware preview of Document Inspection, built from the real components (FieldCard, ValueKindTag, evidence panel). It shows one page of a DEV synthetic bundle (`dev-02/doc3.pdf`, a commercial invoice), the fields the model actually extracted from it in dev pass 1 (arm A, `gemini-3.5-flash-lite`, prompt `extract-v1`), and the cited excerpt highlighted where it really is on the page.
   - **It is a static export of real data.** `backend/scripts/export_home_example.py` reads a *copy* of the run database through the backend's own field service, so values and value kinds are exactly what the API serves.
   - **The script refuses any bundle that is not `dev-*`**, so held-out data is never read. It also checks the document's SHA-256 against the dataset file.
   - **It renders the page and locates each verified excerpt** with a text search on the page's text layer. That gives the highlight boxes: real coordinates, not drawn ones.
   - **Labelling.** The shot is labelled "Synthetic example" in its title bar and caption. It is `inert` and hidden from assistive technology as an illustration; the caption describes it.
   - **No live call.** The export makes no model call and no network request, and nothing under `eval/` is written or run.
2. **Real page thumbnails.** `GET /documents/{id}/pages/{n}/thumbnail` (spec AC-88) renders a 320px-wide PNG with the existing upload sandbox and the page-rendering limits. The render function is a new service-level module run through `run_sandboxed`, so no adapter changed.
   - **Caching.** Results go into a bounded in-memory LRU keyed by document hash, page and width, and are never written to disk. Deleting a shipment therefore leaves no derived image (the data-retention rule), and a deleted document is never served from the cache.
   - **Browser caching** uses an ETag and `private` caching.
   - **In the UI,** thumbnails sit in a fixed paper-ratio frame, load lazily and fade in. A row without a document shows a neutral icon in the same frame, so nothing shifts.
   - **They appear** in Recent shipments, in the Upload tile (the latest documents) and in a "Waiting in the queue" strip in the pipeline section.
3. **Bento mini-previews** are live and built from our components: a mini pipeline (queue counts), mini tables (exceptions by severity, reconciliation by status), a mini audit list and usage meters. One static item, the evidence highlight in the Review tile, comes from the labelled synthetic example.
4. **Logo.** An original mark: a rounded accent tile with three stacked cargo containers and a tick (verified data). It is drawn in SVG with token colours, so it follows the theme. `public/favicon.svg` uses the same geometry with the accent colours and a dark-mode media query.
5. **Paper** is white in both themes (`--paper`, with `--paper-ink` for text on it, contrast-tested), like a document in Preview.

## Consequences
- **The hero example must be re-exported** if the field service's output shape changes. The script is the one way to do it.
- **The example PNG is about 100 KB**, in the production bundle. Thumbnails cost one sandboxed render per page per process lifetime.
