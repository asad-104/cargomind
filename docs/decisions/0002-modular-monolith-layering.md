# ADR 0002 — Modular monolith with a pure pipeline layer

**Status:** Accepted

## Context
The app runs on one 8 GB Mac, processes one document at a time, and must be easy to test. The core value (normalization, validation, reconciliation) must be deterministic and testable without I/O or the model.

## Decision
One FastAPI process with packages `api → services → pipeline`, with `adapters` and `db` underneath (see `docs/architecture.md` §2).
- `pipeline` is pure: it takes data and returns data, and imports no I/O, database, HTTP or model client. Ports such as the model interface are Protocols defined at the boundary and implemented in `adapters`.
- `api` never touches `db` or `adapters` directly.
- An import test enforces the rule (spec AC-31).

## Alternatives considered
- **Microservices:** operational overhead and memory cost, with no demonstrated need.
- **Flat package:** model calls and I/O leak into validation logic, and becomes hard to test deterministically.
- **Hexagonal with full DI framework:** more ceremony than this size needs; plain Protocols and constructor injection are enough.

## Consequences
- Validation and reconciliation are unit-testable with plain data.
- The model can be swapped for a fake in all non-integration tests.
- Services carry the orchestration logic and need integration tests.
