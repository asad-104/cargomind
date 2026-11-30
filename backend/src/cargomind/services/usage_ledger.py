"""Shared usage ledger (ADR 0041): one record of every model call, whoever made it.

The app's gateway and the evaluation runner both write here, and both read their per-model
RPM, input TPM and RPD from here. Neither can use quota the other cannot see: one Gemini
free-tier project has one quota, whichever process spends it.

- **Store.** A separate SQLite file (`USAGE_LEDGER_PATH`, default `data/usage-ledger.db`),
  so the app database and every evaluation workspace database can share it. WAL mode and a
  busy timeout, as for the app database.
- **Reservation.** Before a request is sent, `reserve` checks the quota and inserts a
  `reserved` row with the estimated input tokens. It does both in one `BEGIN IMMEDIATE`
  transaction, so two processes can never both take the last request of a minute or a day.
  After the call, `complete` stores the provider-reported usage and the outcome. A request
  that was never sent is `cancel`led (its row deleted).
- **Counting** (same rules as before, ADR 0026):
  - Every request that may have reached the provider counts: succeeded, failed, timeout,
    rate_limited, and reserved rows not yet completed.
  - Cache hits are recorded but never count.
  - Input tokens are the provider's count. A reservation counts its estimate until it is
    completed. A completed call without a reported count counts 0, as before.
- **Sources:** `app`, or `evaluation:<run id>`.
- **Never stored:** prompt or response text, document content, keys.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cargomind.services import quota

SCHEMA_VERSION = 1
APP = "app"
EVALUATION_PREFIX = "evaluation:"
RESERVED = "reserved"
CACHE_HIT = "cache_hit"
_TS = "%Y-%m-%d %H:%M:%S.%f"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ref TEXT UNIQUE,
    source TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL,
    estimated_input_tokens INTEGER,
    input_tokens INTEGER,
    output_tokens INTEGER,
    thought_tokens INTEGER,
    http_status INTEGER,
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_ledger_model_time ON ledger_calls (model, created_at);
CREATE INDEX IF NOT EXISTS ix_ledger_time ON ledger_calls (created_at);
"""

#: Rows that may have reached the provider (all but cache hits).
_SENT = f"status != '{CACHE_HIT}'"
#: Input tokens a row counts: the provider's count, or the estimate while reserved.
_INPUT = (
    f"COALESCE(input_tokens, CASE WHEN status = '{RESERVED}' THEN estimated_input_tokens END, 0)"
)


def model_call_ref(call_id: str) -> str:
    """Links a ledger row to its `model_calls` row (and keeps the history import idempotent)."""
    return f"model-call:{call_id}"


def evaluation_source(run_id: str) -> str:
    return f"{EVALUATION_PREFIX}{run_id}"


def source_kind(source: str) -> str:
    return "evaluation" if source.startswith(EVALUATION_PREFIX) else "app"


def _ts(when: datetime) -> str:
    return when.astimezone(UTC).strftime(_TS)


def _dt(text: str | None) -> datetime | None:
    return datetime.strptime(text, _TS).replace(tzinfo=UTC) if text else None


@dataclass(frozen=True)
class Reservation:
    id: int
    decision: quota.QuotaDecision


@dataclass(frozen=True)
class SourceTotals:
    requests: int
    input_tokens: int
    output_tokens: int
    thought_tokens: int
    unknown_usage: int


class UsageLedger:
    def __init__(self, path: Path, busy_timeout_ms: int = 30_000) -> None:
        self.path = path
        self._busy_timeout_ms = busy_timeout_ms
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript(_SCHEMA)
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            elif version != SCHEMA_VERSION:
                raise RuntimeError(f"usage ledger schema {version} is not {SCHEMA_VERSION}")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path, timeout=self._busy_timeout_ms / 1000, isolation_level=None)
        try:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute(f"PRAGMA busy_timeout={self._busy_timeout_ms}")
            yield con
        finally:
            con.close()

    @contextmanager
    def _immediate(self) -> Iterator[sqlite3.Connection]:
        """A write transaction taken before reading, so check-then-insert is atomic across
        processes."""
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
            except BaseException:
                con.execute("ROLLBACK")
                raise
            con.execute("COMMIT")

    # --- quota ---

    @staticmethod
    def _usage(con: sqlite3.Connection, model: str, now: datetime) -> quota.ModelUsage:
        start = _ts(quota.day_start(now))
        window = _ts(now - quota.WINDOW)
        today = con.execute(
            f"SELECT COUNT(*), COALESCE(SUM({_INPUT}), 0), COALESCE(SUM(output_tokens), 0), "  # noqa: S608 - module constants only
            f"COALESCE(SUM(thought_tokens), 0) FROM ledger_calls "
            f"WHERE model = ? AND {_SENT} AND created_at >= ?",
            (model, start),
        ).fetchone()
        minute = con.execute(
            f"SELECT COUNT(*), COALESCE(SUM({_INPUT}), 0), MIN(created_at) FROM ledger_calls "  # noqa: S608 - module constants only
            f"WHERE model = ? AND {_SENT} AND created_at > ?",
            (model, window),
        ).fetchone()
        hits = con.execute(
            "SELECT COUNT(*) FROM ledger_calls WHERE model = ? AND status = ? AND created_at >= ?",
            (model, CACHE_HIT, start),
        ).fetchone()[0]
        return quota.ModelUsage(
            requests_minute=int(minute[0]),
            input_tokens_minute=int(minute[1]),
            requests_today=int(today[0]),
            input_tokens_today=int(today[1]),
            output_tokens_today=int(today[2]),
            thought_tokens_today=int(today[3]),
            cache_hits_today=int(hits),
            oldest_in_window=_dt(minute[2]),
        )

    def usage(self, model: str, now: datetime) -> quota.ModelUsage:
        with self._connect() as con:
            return self._usage(con, model, now)

    def reserve(
        self,
        *,
        source: str,
        provider: str,
        model: str,
        estimated_input_tokens: int,
        limits: quota.ModelLimits,
        now: datetime,
    ) -> Reservation | quota.QuotaDecision:
        """Check the quota and, if allowed, reserve one request (atomically)."""
        with self._immediate() as con:
            decision = quota.decide(
                self._usage(con, model, now), limits, estimated_input_tokens, now
            )
            if not decision.allowed:
                return decision
            cur = con.execute(
                "INSERT INTO ledger_calls (source, provider, model, status, "
                "estimated_input_tokens, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (source, provider, model, RESERVED, estimated_input_tokens, _ts(now)),
            )
            return Reservation(int(cur.lastrowid or 0), decision)

    def complete(
        self,
        reservation_id: int,
        *,
        status: str,
        now: datetime,
        ref: str | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        thought_tokens: int | None = None,
        http_status: int | None = None,
    ) -> None:
        if status in (RESERVED, CACHE_HIT):
            raise ValueError(f"a sent request cannot complete as {status}")
        with self._immediate() as con:
            con.execute(
                "UPDATE ledger_calls SET status = ?, ref = ?, input_tokens = ?, output_tokens = ?, "
                "thought_tokens = ?, http_status = ?, completed_at = ? WHERE id = ?",
                (
                    status,
                    ref,
                    input_tokens,
                    output_tokens,
                    thought_tokens,
                    http_status,
                    _ts(now),
                    reservation_id,
                ),
            )

    def cancel(self, reservation_id: int) -> None:
        """The reserved request was never sent: it does not count."""
        with self._immediate() as con:
            con.execute(
                "DELETE FROM ledger_calls WHERE id = ? AND status = ?", (reservation_id, RESERVED)
            )

    def record(
        self,
        *,
        source: str,
        provider: str,
        model: str,
        status: str,
        now: datetime,
        ref: str | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        thought_tokens: int | None = None,
        http_status: int | None = None,
    ) -> None:
        """A completed row in one step: cache hits, and imported history (`ref` keeps an
        import idempotent)."""
        with self._immediate() as con:
            con.execute(
                "INSERT OR IGNORE INTO ledger_calls (ref, source, provider, model, status, "
                "input_tokens, output_tokens, thought_tokens, http_status, created_at, "
                "completed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    ref,
                    source,
                    provider,
                    model,
                    status,
                    input_tokens,
                    output_tokens,
                    thought_tokens,
                    http_status,
                    _ts(now),
                    _ts(now),
                ),
            )

    # --- reads for /usage and the budget ---

    def tokens_between(self, start: datetime, end: datetime) -> int:
        """Input + output + thought tokens of every source (the monthly budget)."""
        with self._connect() as con:
            row = con.execute(
                f"SELECT COALESCE(SUM({_INPUT}), 0) + COALESCE(SUM(output_tokens), 0) "  # noqa: S608 - module constants only
                f"+ COALESCE(SUM(thought_tokens), 0) FROM ledger_calls "
                f"WHERE {_SENT} AND created_at >= ? AND created_at < ?",
                (_ts(start), _ts(end)),
            ).fetchone()
        return int(row[0])

    def totals_by_kind(
        self, start: datetime, end: datetime, model: str | None = None
    ) -> dict[str, SourceTotals]:
        """Sent requests and tokens per source kind (`app`, `evaluation`)."""
        where = f"{_SENT} AND created_at >= ? AND created_at < ?"
        params: list[Any] = [_ts(start), _ts(end)]
        if model is not None:
            where += " AND model = ?"
            params.append(model)
        out = {k: SourceTotals(0, 0, 0, 0, 0) for k in ("app", "evaluation")}
        with self._connect() as con:
            rows = con.execute(
                f"SELECT CASE WHEN source LIKE '{EVALUATION_PREFIX}%' THEN 'evaluation' "  # noqa: S608 - module constants only
                f"ELSE 'app' END AS kind, COUNT(*), COALESCE(SUM({_INPUT}), 0), "
                f"COALESCE(SUM(output_tokens), 0), COALESCE(SUM(thought_tokens), 0), "
                f"SUM(CASE WHEN input_tokens IS NULL OR output_tokens IS NULL THEN 1 ELSE 0 END) "
                f"FROM ledger_calls WHERE {where} GROUP BY kind",
                params,
            ).fetchall()
        for kind, n, inp, outp, thought, unknown in rows:
            out[str(kind)] = SourceTotals(int(n), int(inp), int(outp), int(thought), int(unknown))
        return out

    def evaluation_runs(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        """Requests per evaluation run in the period (for the Usage page)."""
        with self._connect() as con:
            rows = con.execute(
                f"SELECT source, COUNT(*), COALESCE(SUM({_INPUT}), 0) FROM ledger_calls "  # noqa: S608 - module constants only
                f"WHERE {_SENT} AND source LIKE '{EVALUATION_PREFIX}%' "
                f"AND created_at >= ? AND created_at < ? GROUP BY source ORDER BY source",
                (_ts(start), _ts(end)),
            ).fetchall()
        return [
            {"run_id": s[len(EVALUATION_PREFIX) :], "requests": int(n), "input_tokens": int(t)}
            for s, n, t in rows
        ]

    def models_seen(self, since: datetime) -> set[str]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT DISTINCT model FROM ledger_calls WHERE created_at >= ?", (_ts(since),)
            ).fetchall()
        return {str(r[0]) for r in rows}


def import_model_calls(ledger: UsageLedger, rows: list[Any], since: datetime) -> int:
    """Copy this app's earlier `model_calls` rows (made before the ledger existed) into the
    ledger, once: each row keeps its ID as `ref`, so a second import adds nothing."""
    added = 0
    for r in rows:
        if r.created_at is None or r.created_at.replace(tzinfo=UTC) < since:
            continue
        ledger.record(
            ref=model_call_ref(str(r.id)),
            source=APP,
            provider=r.provider,
            model=r.model,
            status=str(getattr(r.status, "value", r.status)),
            now=r.created_at.replace(tzinfo=UTC),
            input_tokens=r.input_tokens,
            output_tokens=r.output_tokens,
            thought_tokens=r.thought_tokens,
            http_status=r.http_status,
        )
        added += 1
    return added


#: Earlier app calls older than this cannot affect any daily or monthly window.
IMPORT_WINDOW = timedelta(days=32)
