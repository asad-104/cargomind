"""Test-only reset helper for the Playwright backends (never part of the app).

Playwright starts two throwaway backends per run (frontend/playwright.config.ts). Right after
each is seeded or migrated, and before it starts serving, its folder is copied to
`<folder>.pristine`. Every test that uses a backend first sends `POST /reset` here, which puts
each backend's database and files back to that pristine copy. So no test sees another test's
writes, and the result never depends on the order the tests run in.

How a backend is restored, while it keeps running:
1. Wait (up to 15 s) until no job is `running`, so the worker is never mid-write.
2. Every SQLite database in the pristine copy is written over the live one with SQLite's
   online backup API, which takes the proper locks; the app's connections see the restored
   content at their next transaction. `-wal` and `-shm` files are left to SQLite.
3. Other files are copied back when they differ, and files the tests added are removed.
   Folders are kept. A database the app created after the copy was taken (the usage
   ledger; these backends have no model key, so it records nothing) is left alone.

Listens on 127.0.0.1 only. Usage:
  python e2e_reset_server.py --port 8797 --target <live folder> [--target <live folder> ...]
"""

from __future__ import annotations

import argparse
import filecmp
import shutil
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DB_SUFFIX = ".db"
SQLITE_SIDECARS = ("-wal", "-shm", "-journal")
RUNNING_WAIT_SECONDS = 15.0


def _is_sidecar(path: Path) -> bool:
    return any(path.name.endswith(DB_SUFFIX + s) for s in SQLITE_SIDECARS)


def _wait_until_idle(live: Path) -> None:
    deadline = time.monotonic() + RUNNING_WAIT_SECONDS
    for db in live.rglob(f"*{DB_SUFFIX}"):
        con = sqlite3.connect(db, timeout=10)
        try:
            has_jobs = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'processing_jobs'"
            ).fetchone()
            while has_jobs and time.monotonic() < deadline:
                running = con.execute(
                    "SELECT COUNT(*) FROM processing_jobs WHERE status = 'running'"
                ).fetchone()[0]
                if not running:
                    break
                time.sleep(0.05)
        finally:
            con.close()


def _restore_db(source: Path, target: Path) -> None:
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(target, timeout=30)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def restore(live: Path) -> None:
    """Put `live` back to `<live>.pristine`."""
    pristine = live.with_name(live.name + ".pristine")
    if not pristine.is_dir():
        raise FileNotFoundError(f"no pristine copy at {pristine}")
    _wait_until_idle(live)
    wanted: set[Path] = set()
    for src in sorted(pristine.rglob("*")):
        rel = src.relative_to(pristine)
        dst = live / rel
        wanted.add(rel)
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
        elif _is_sidecar(src):
            continue
        elif src.name.endswith(DB_SUFFIX):
            _restore_db(src, dst)
        elif not dst.exists() or not filecmp.cmp(src, dst, shallow=False):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    # Folders are kept (the app creates some at startup, after the copy was taken).
    for path in live.rglob("*"):
        rel = path.relative_to(live)
        if path.is_dir() or rel in wanted or _is_sidecar(path) or path.name.endswith(DB_SUFFIX):
            continue
        path.unlink()


class _Handler(BaseHTTPRequestHandler):
    targets: tuple[Path, ...] = ()
    lock = threading.Lock()

    def do_GET(self) -> None:
        self._reply(200 if self.path == "/health" else 404)

    def do_POST(self) -> None:
        if self.path != "/reset":
            self._reply(404)
            return
        with self.lock:
            for live in self.targets:
                if live.is_dir():
                    restore(live)
        self._reply(204)

    def _reply(self, status: int) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--target", type=Path, action="append", required=True)
    args = parser.parse_args()
    _Handler.targets = tuple(t.resolve() for t in args.target)
    ThreadingHTTPServer(("127.0.0.1", args.port), _Handler).serve_forever()


if __name__ == "__main__":
    main()
