# ADR 0016 — Upload security

**Status:** Accepted
**Revised:** 2026-11-09 (Phase 1 revisions, before implementation): PDF parsing runs in a killable subprocess.

## Context
Uploads are untrusted binary files parsed on a developer laptop.

## Decision
- **Allowed types:** PDF, PNG, JPEG, detected from magic bytes. Extension and declared MIME are ignored for the decision.
- **Size limit** *(default 20 MB)*, enforced while streaming; the body is never fully buffered first.
- **PDF:** page limit *(default 50)*, decompression limit *(default 200 MB total)*, parse timeout *(default 30 s)*; encrypted PDFs are rejected. Parsing uses `pypdf` (no JavaScript, no embedded file extraction). Embedded files, forms and scripts are ignored, never executed.
- **PDF parsing runs in a separate, killable subprocess** so the parse timeout (AC-06) and the memory cap *(default 512 MB)* are enforceable:
  - The parent kills the child when the timeout elapses or the child's resident memory exceeds the cap.
  - The child returns per-page text and metadata only, over a pipe.
  - A killed or crashed child marks the document `failed` with a recorded reason and never affects the worker.
- **Images:** Pillow with `MAX_IMAGE_PIXELS` *(default 50 MP)*; dimensions are checked before full decode.
- **Storage:** server-generated UUID names under a configured storage root outside any served directory. The original filename is stored only as sanitised metadata. Files are written with permissions 0600. The SHA-256 of each file is stored.
- Files are served back through an endpoint that streams by UUID with `Content-Disposition: attachment` or inline with the correct type and `X-Content-Type-Options: nosniff`.
- One failed document never fails the shipment or the worker.

## Alternatives considered
- **Trusting MIME or extension:** trivially spoofed.
- **In-process parsing with a thread watchdog:** Python threads cannot be killed, so a hung or memory-hungry parse could not be stopped.
- **Full OS sandbox (seccomp, containers):** stronger isolation, but not available on macOS without extra tooling, and Docker is not run locally.

## Consequences
- Specific failure reasons are recorded and tested (AC-01 to AC-08).
- Each PDF parse pays a subprocess start-up cost, which is acceptable at one document at a time.
- On macOS, `setrlimit` address-space limits are not reliably enforced, so the memory cap relies on the parent monitoring the child's RSS. The exact mechanism and its test are verified in Phase 2.
