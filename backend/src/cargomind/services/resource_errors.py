"""Classify resource failures that are not bugs: a locked SQLite database and a full disk.

Used by the API (HTTP 503 `database_busy`, HTTP 507 `insufficient_storage`) and by the
worker (the job pauses and retries instead of failing; docs/failure-modes.md). Anything
else stays an ordinary error.
"""

from __future__ import annotations

import errno
import sqlite3

from sqlalchemy.exc import OperationalError

_FULL_ERRNOS = {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}

#: Seconds a client or the worker waits before trying again.
DATABASE_BUSY_RETRY_SECONDS = 30
STORAGE_FULL_RETRY_SECONDS = 600


def _chain(exc: BaseException) -> list[BaseException]:
    seen: list[BaseException] = []
    current: BaseException | None = exc
    while current is not None and current not in seen and len(seen) < 10:
        seen.append(current)
        current = current.__cause__ or current.__context__
    return seen


def _sqlite_message(exc: BaseException) -> str:
    if isinstance(exc, OperationalError):
        return str(exc.orig).lower()
    if isinstance(exc, sqlite3.OperationalError):
        return str(exc).lower()
    return ""


def is_database_busy(exc: BaseException) -> bool:
    """SQLite gave up waiting for a lock (after the busy timeout)."""
    return any(
        "database is locked" in (m := _sqlite_message(e)) or "database table is locked" in m
        for e in _chain(exc)
    )


def is_storage_full(exc: BaseException) -> bool:
    """The disk (or quota) is full: an OS write error or SQLite's own report."""
    for e in _chain(exc):
        if isinstance(e, OSError) and e.errno in _FULL_ERRNOS:
            return True
        if "database or disk is full" in _sqlite_message(e):
            return True
    return False
