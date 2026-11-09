# ADR 0003 — SQLite with SQLAlchemy and Alembic

**Status:** Accepted

## Context
Single user, single machine, one worker, limited memory. Entities need keys, constraints and migrations. CLAUDE.md forbids PostgreSQL without a demonstrated need.

## Decision
- SQLite through SQLAlchemy 2.x, with schema changes only via Alembic migrations.
- Connections set `journal_mode=WAL`, `foreign_keys=ON` and a `busy_timeout` *(default 5000 ms)*; transactions are kept short.
- Local check (Phase 1): SQLite 3.54.1 ships with the local Python 3.12, which supports `UPDATE … RETURNING` (≥ 3.35).
- Money and quantities are stored as decimal strings or integer minor units, never floats.

## Alternatives considered
- **PostgreSQL:** better concurrency, but a separate server and more memory, with no need at one writer.
- **Raw `sqlite3`:** no migrations or typed models.
- **Document store / JSON files:** no constraints or transactions.

## Consequences
- Zero-ops local database; tests can use temporary files or in-memory DBs.
- Writer concurrency is limited; acceptable with one worker plus API writes in WAL mode.
- A later move to PostgreSQL would need a new ADR and migration work; SQLAlchemy limits the blast radius.
