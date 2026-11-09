# ADR 0004 — DB-backed in-process job queue

**Status:** Accepted

## Context
Documents must be processed in the background, one at a time, surviving restarts, without Redis or Celery.

## Decision
- A `processing_jobs` table is the queue. One worker task is started in the FastAPI lifespan.
- **Claim:** a single atomic statement
  `UPDATE processing_jobs SET status='running', claimed_at=… WHERE id = (SELECT id FROM processing_jobs WHERE status='queued' AND (not_before IS NULL OR not_before <= now) ORDER BY created_at LIMIT 1) AND status='queued' RETURNING …`
  (supported by local SQLite 3.54.1).
- **Startup:** all `running` jobs are reset to `queued`, with an audit event.
- **Idempotency:** results are keyed by (document, page, pipeline version). Re-runs replace AI results for unreviewed fields only, never human-confirmed ones.
- **Pause:** `paused` jobs carry `pause_reason` and `not_before`, and the worker re-queues them when the condition clears.
- Concurrency is one job at a time.

## Alternatives considered
- **Celery + Redis:** extra services and memory, forbidden without need.
- **In-memory asyncio queue:** loses jobs on restart.
- **`BEGIN IMMEDIATE` + select-then-update:** would be the fallback claim strategy if `RETURNING` were unavailable; not needed.

## Consequences
- Simple, restart-safe and inspectable with SQL.
- Throughput is limited to one document at a time, which is intended for 8 GB and the free-tier rate limit.
- The worker shares the API process, so a crash in the worker loop must be contained (AC-13).
