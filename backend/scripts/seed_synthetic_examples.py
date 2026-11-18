"""Seed a SCRATCH database with real recorded dev-pass results for a few DEV bundles.

Screenshots and manual viewing of the Shipments screens need populated data. This script
copies real, recorded outputs; it invents nothing and calls no model:

- Source: a dev-pass run of arm A (default `eval/runs/dev-pass-2/A`): its database is a
  CargoMind database written by the real pipeline during the run. It is read from a
  temporary COPY; the run directory is never written.
- Only DEV bundles (`dev-NN`, present in eval/datasets/dev). Held-out data is never read.
- Each stored file is checked against its dev dataset file by SHA-256.
- Copied per shipment: the shipment, its documents, pages, jobs, extracted fields,
  validation, reconciliation, exceptions, review actions, audit events and model-call
  metadata. The response cache (raw model output) is not copied.
- Each seeded shipment gets one `synthetic_example_seeded` audit event naming its bundle and
  source run. The UI labels such shipments "Synthetic example"; nothing else creates that
  event.
- The target must be a new, empty directory. The app's own database (data/cargomind.db) is
  refused.

Usage (repo root):
  PYTHONPATH=backend/src backend/.venv/bin/python backend/scripts/seed_synthetic_examples.py \\
    --out /tmp/cargomind-scratch
  then run the app on it:
  DATABASE_URL=sqlite:////tmp/cargomind-scratch/cargomind.db DATA_DIR=/tmp/cargomind-scratch/data \\
    make dev
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import Table, create_engine, select

from cargomind.db.models import Base
from cargomind.services.summaries import SYNTHETIC_EVENT

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
DEV = REPO / "eval" / "datasets" / "dev"
DEFAULT_SOURCE = REPO / "eval" / "runs" / "dev-pass-2" / "A"
#: dev-02 text-layer pages; dev-08 scanned (OCR) pages; dev-01 a three-page document;
#: dev-15 and dev-16 pages whose extraction failed (dev-16 also multi-page scans); dev-14.
DEFAULT_BUNDLES = ("dev-01", "dev-02", "dev-08", "dev-14", "dev-15", "dev-16")
APP_DATA = (REPO / "data").resolve()
SKIP_TABLES = {"response_cache", "alembic_version"}
_BUNDLE = re.compile(r"dev-\d{2}")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _migrate(url: str) -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")


def _refuse(message: str) -> None:
    sys.exit(f"refusing: {message}")


def _check_out(out: Path) -> None:
    resolved = out.resolve()
    if resolved == APP_DATA or APP_DATA in resolved.parents or resolved in APP_DATA.parents:
        _refuse("the target overlaps the app's data directory (data/cargomind.db)")
    if out.exists() and any(out.iterdir()):
        _refuse(f"{out} is not empty; use a new directory")


def _rows(conn: Any, table: Table, ids: dict[str, set[str]]) -> list[dict[str, Any]]:
    cols = table.c
    if table.name == "shipments":
        where = cols.id.in_(ids["shipment"])
    elif "shipment_id" in cols:
        where = cols.shipment_id.in_(ids["shipment"])
    elif "document_id" in cols and "job_id" in cols:
        where = cols.document_id.in_(ids["document"]) | cols.job_id.in_(ids["job"])
    elif "document_id" in cols:
        where = cols.document_id.in_(ids["document"])
    else:
        return []
    return [dict(r._mapping) for r in conn.execute(select(table).where(where))]


def seed(out: Path, source: Path, bundles: list[str]) -> dict[str, Any]:
    _check_out(out)
    for bundle in bundles:
        if not _BUNDLE.fullmatch(bundle) or not (DEV / bundle).is_dir():
            _refuse(f"{bundle!r} is not a DEV bundle")
    if not (source / "eval.db").is_file():
        _refuse(f"no recorded run database at {source / 'eval.db'}")
    out.mkdir(parents=True, exist_ok=True)
    uploads = out / "data" / "uploads"
    uploads.mkdir(parents=True)
    (out / "data" / "tmp").mkdir()
    target_url = f"sqlite:///{out / 'cargomind.db'}"
    _migrate(target_url)
    copied: dict[str, int] = {}
    with tempfile.TemporaryDirectory() as tmp:
        for f in source.glob("eval.db*"):
            shutil.copy2(f, Path(tmp) / f.name)
        src = create_engine(f"sqlite:///{Path(tmp) / 'eval.db'}")
        dst = create_engine(target_url)
        shipments = Base.metadata.tables["shipments"]
        documents = Base.metadata.tables["documents"]
        jobs = Base.metadata.tables["processing_jobs"]
        with src.connect() as s:
            chosen: dict[str, str] = {}
            for bundle in bundles:
                row = s.execute(
                    select(shipments.c.id)
                    .where(shipments.c.name == bundle)
                    .order_by(shipments.c.created_at.desc())
                ).first()
                if row is None:
                    _refuse(f"{bundle} is not in the recorded run")
                chosen[row[0]] = bundle
            docs = s.execute(select(documents).where(documents.c.shipment_id.in_(chosen))).all()
            ids = {
                "shipment": set(chosen),
                "document": {d.id for d in docs},
                "job": set(
                    s.scalars(select(jobs.c.id).where(jobs.c.document_id.in_({d.id for d in docs})))
                ),
            }
            for d in docs:
                stored = source / "data" / "uploads" / d.stored_name
                dataset = DEV / chosen[d.shipment_id] / d.original_filename
                if _sha(stored) != d.sha256 or _sha(dataset) != d.sha256:
                    _refuse(f"{d.original_filename} does not match its dev dataset file")
                shutil.copy2(stored, uploads / d.stored_name)
            with dst.begin() as t:
                for table in Base.metadata.sorted_tables:
                    if table.name in SKIP_TABLES:
                        continue
                    rows = _rows(s, table, ids)
                    if rows:
                        t.execute(table.insert(), rows)
                    copied[table.name] = len(rows)
    # The label: one audit event per seeded shipment, written only by this script.
    from cargomind.db.session import make_engine, make_session_factory
    from cargomind.services import audit

    with make_session_factory(make_engine(target_url))() as session:
        for sid, bundle in chosen.items():
            audit.record(
                session,
                SYNTHETIC_EVENT,
                actor="seed-script",
                shipment_id=sid,
                entity_type="shipment",
                entity_id=sid,
                details={"bundle": bundle, "source_run": str(source.relative_to(REPO))},
            )
        session.commit()
    return {"shipments": len(chosen), "rows": copied}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True, help="new, empty scratch directory")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--bundles", default=",".join(DEFAULT_BUNDLES))
    args = parser.parse_args()
    result = seed(args.out, args.source.resolve(), args.bundles.split(","))
    print(f"seeded {result['shipments']} synthetic-example shipments into {args.out}")
    for name, n in result["rows"].items():
        if n:
            print(f"  {name}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
