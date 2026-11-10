"""Maintenance commands: `python -m cargomind.cli backup-db | reset-db --yes`.

Documented in docs/runbook.md.
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

from cargomind.config import get_settings
from cargomind.db.session import sqlite_path


def backup_db(out: Path | None = None) -> Path:
    """Consistent copy using SQLite's online backup API (safe while the app runs)."""
    settings = get_settings()
    source = sqlite_path(settings.database_url)
    if source is None or not source.exists():
        raise SystemExit(f"No SQLite database found at {settings.database_url}")
    if out is None:
        settings.backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        out = settings.backups_dir / f"cargomind-{stamp}.db"
    out.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(source)
    dst = sqlite3.connect(out)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return out


def reset_db() -> list[Path]:
    """Delete the database (and WAL/SHM), uploads and temp files. Backups are kept."""
    settings = get_settings()
    removed: list[Path] = []
    db = sqlite_path(settings.database_url)
    if db is not None:
        for suffix in ("", "-wal", "-shm"):
            path = Path(f"{db}{suffix}")
            if path.exists():
                path.unlink()
                removed.append(path)
    for directory in (settings.uploads_dir, settings.tmp_dir):
        if directory.exists():
            shutil.rmtree(directory)
            removed.append(directory)
    return removed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cargomind.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    backup = sub.add_parser("backup-db", help="online backup of the SQLite database")
    backup.add_argument("--out", type=Path, default=None)
    schema = sub.add_parser("export-schema", help="write the export JSON Schema")
    schema.add_argument("--out", type=Path, default=Path("docs/schemas/export-v1.schema.json"))
    reset = sub.add_parser("reset-db", help="delete database, uploads and temp files")
    reset.add_argument("--yes", action="store_true", help="confirm deletion")
    args = parser.parse_args(argv)

    if args.command == "export-schema":
        from cargomind.services.export import schema_text

        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(schema_text())
        print(f"Export schema written to {args.out}")
        return 0
    if args.command == "backup-db":
        print(f"Backup written to {backup_db(args.out)}")
        return 0
    if not args.yes:
        print("Refusing to reset without --yes (deletes the database and uploaded files).")
        return 2
    removed = reset_db()
    print("Removed:" if removed else "Nothing to remove.")
    for path in removed:
        print(f"  {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
