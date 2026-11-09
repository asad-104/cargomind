# ADR 0016 — Upload security

**Status:** Accepted

## Context
Uploads are untrusted binary files parsed on a developer laptop.

## Decision
- **Allowed types:** PDF, PNG, JPEG, detected from magic bytes. Extension and declared MIME are ignored for the decision.
- **Size limit** *(default 20 MB)*, enforced while streaming; the body is never fully buffered first.
- **PDF:** page limit *(default 50)*, decompression limit *(default 200 MB total)*, parse timeout *(default 30 s)*; encrypted PDFs are rejected. Parsing uses `pypdf` (no JavaScript, no embedded file extraction). Embedded files, forms and scripts are ignored, never executed.
- **Images:** Pillow with `MAX_IMAGE_PIXELS` *(default 50 MP)*; dimensions are checked before full decode.
- **Storage:** server-generated UUID names under a configured storage root outside any served directory. The original filename is stored only as sanitised metadata. Files are written with permissions 0600. The SHA-256 of each file is stored.
- Files are served back through an endpoint that streams by UUID with `Content-Disposition: attachment` or inline with the correct type and `X-Content-Type-Options: nosniff`.
- One failed document never fails the shipment or the worker.

## Alternatives considered
- **Trusting MIME or extension:** trivially spoofed.
- **Sandboxed parsing in a separate process:** stronger isolation; deferred. The parse timeout uses a subprocess or thread watchdog, chosen in Phase 2.

## Consequences
- Specific failure reasons are recorded and tested (AC-01 to AC-08).
