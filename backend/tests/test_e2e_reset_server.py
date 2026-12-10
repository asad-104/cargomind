"""The Playwright reset helper restores a live backend folder to its pristine copy.

backend/scripts/e2e_reset_server.py is test tooling (never part of the app); it makes every
browser test self-contained. Checked here: databases are restored through SQLite's backup API
while a connection stays open, changed files are copied back, added files are removed, and
folders and SQLite side files are kept.
"""

from __future__ import annotations

import importlib.util
import shutil
import sqlite3
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "e2e_reset_server.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("e2e_reset_server", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _make_pristine(root: Path) -> Path:
    live = root / "s"
    (live / "data" / "uploads").mkdir(parents=True)
    con = sqlite3.connect(live / "cargomind.db")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE processing_jobs (id INTEGER PRIMARY KEY, status TEXT)")
    con.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)")
    con.execute("INSERT INTO notes (body) VALUES ('seeded')")
    con.commit()
    con.close()
    (live / "data" / "uploads" / "seeded.pdf").write_bytes(b"%PDF-seeded")
    shutil.copytree(live, root / "s.pristine")
    return live


def test_restore_undoes_database_and_file_changes(tmp_path: Path) -> None:
    reset = _load()
    live = _make_pristine(tmp_path)
    app = sqlite3.connect(live / "cargomind.db")  # like the running app's pooled connection
    app.execute("INSERT INTO notes (body) VALUES ('written by a test')")
    app.execute("UPDATE notes SET body = 'changed' WHERE id = 1")
    app.commit()
    (live / "data" / "uploads" / "seeded.pdf").write_bytes(b"overwritten")
    (live / "data" / "uploads" / "added.pdf").write_bytes(b"%PDF-added")
    (live / "data" / "tmp").mkdir()

    reset.restore(live)

    assert app.execute("SELECT body FROM notes ORDER BY id").fetchall() == [("seeded",)]
    app.close()
    assert (live / "data" / "uploads" / "seeded.pdf").read_bytes() == b"%PDF-seeded"
    assert not (live / "data" / "uploads" / "added.pdf").exists()
    assert (live / "data" / "tmp").is_dir()  # folders the app made are kept


def test_restore_is_repeatable_and_refuses_without_a_pristine_copy(tmp_path: Path) -> None:
    reset = _load()
    live = _make_pristine(tmp_path)
    reset.restore(live)
    reset.restore(live)
    con = sqlite3.connect(live / "cargomind.db")
    assert con.execute("SELECT COUNT(*) FROM notes").fetchone() == (1,)
    con.close()
    shutil.rmtree(tmp_path / "s.pristine")
    with pytest.raises(FileNotFoundError, match="pristine"):
        reset.restore(live)
