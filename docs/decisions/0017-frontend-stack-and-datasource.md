# ADR 0017 — Frontend stack and DataSource abstraction

**Status:** Accepted PDF preview superseded by ADR 0038 (2026-11-19): server-rendered page images, no pdf.js.

## Context
The frontend must run against the live API and against a read-only recorded data source for a no-key static demo.

## Decision
- React + TypeScript (strict) + Vite, with React Router for routing.
- API types are generated from the backend OpenAPI schema so the frontend and backend cannot drift silently.
- A single `DataSource` interface with `LiveDataSource` (HTTP to `/api/v1`) and `RecordedDataSource` (static JSON built from cached real evaluation outputs). The mode is chosen at build time, with a dev toggle.
- In recorded mode, write methods are absent from the implementation (not merely hidden), every screen shows a "Recorded" badge, and a test asserts no network calls go to `/api/v1` or any model provider.
- Server state is handled with a small query/caching library (candidate: TanStack Query, MIT; install approval in Phase 5).
- The PDF preview uses pdf.js in the browser.

## Alternatives considered
- **Next.js / SSR:** unnecessary; static hosting is needed for the demo.
- **Mock service worker for the demo:** blurs real vs recorded data.
- **Hand-written API types:** drift risk.

## Consequences
- Every screen must handle loading, empty, error and success for both sources.
