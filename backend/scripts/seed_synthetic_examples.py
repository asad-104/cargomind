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

Review fixtures (`--review-fixtures`, used by the Playwright suite only): states that need
a person's review and a second run, which no recorded run contains. They are made through
the app's own services, by a reviewer named "Fixture reviewer (seed script)", and each
replay is audited with `fixture: true`:

- dev-02 doc3.pdf: the recorded AI read the gross weight as "6,588.8" without its unit (the
  document says 6,588.8 kg). The fixture reviewer corrects it to "6,588.8 kg"; the page's
  recorded AI values are then saved again and the document finalized, as a reprocess
  would. The recorded value differs from the human one, so it becomes a separate AI
  proposal (and its Low exception); the weight comparisons it unblocked are flagged
  source_changed.
- dev-01: its two page-failure exceptions are dismissed with a reason, the shipment is
  approved, and doc1.pdf is finalized again from its stored values, which removes the
  approval (AC-41).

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
    return {"shipments": len(chosen), "rows": copied, "chosen": chosen, "url": target_url}


FIXTURE_REVIEWER = "Fixture reviewer (seed script)"


def _replay(session: Any, doc: Any) -> None:
    """Save the document's recorded AI values again and finalize it, as a reprocess would
    with the same model output. Values, excerpts and provenance are the stored ones."""
    from cargomind.config import Settings
    from cargomind.db.enums import FieldKind, PageTextSource
    from cargomind.db.models import ExtractedField
    from cargomind.pipeline.reconciliation import ReconciliationConfig
    from cargomind.pipeline.validation import ValidationConfig
    from cargomind.services import audit, results
    from cargomind.services.versions import PIPELINE_VERSION

    default = {k: f.default for k, f in Settings.model_fields.items()}
    vcfg = ValidationConfig(
        default["validation_line_tolerance"], default["validation_total_tolerance_per_line"]
    )
    rcfg = ReconciliationConfig(default["reconciliation_weight_relative_tolerance"])
    pages = results.load_pages(session, doc.id) or []
    rows = session.scalars(
        select(ExtractedField).where(
            ExtractedField.document_id == doc.id,
            ExtractedField.kind == FieldKind.extracted,
            ExtractedField.pipeline_version == PIPELINE_VERSION,
        )
    ).all()
    by_page: dict[int, list[Any]] = {}
    for row in rows:
        by_page.setdefault(row.page_number, []).append(row)
    for page, page_rows in sorted(by_page.items()):
        first = page_rows[0]
        prov = results.Provenance(
            provider=first.provider,
            model=first.model,
            model_version=first.model_version,
            prompt_version=first.prompt_version,
            pipeline_version=first.pipeline_version,
            schema_attempt=first.schema_attempt,
            output_repairs=tuple(first.output_repairs or ()),
        )
        text, source = pages[page - 1]
        verify = text if source != PageTextSource.unavailable else None
        values = [results.FlatValue(r.field_path, r.raw_value, r.source_excerpt) for r in page_rows]
        results.save_page_fields(session, doc, page, verify, values, prov)
    summary = results.finalize_document(session, doc, PIPELINE_VERSION, vcfg, rcfg)
    audit.record(
        session,
        "document_finalized",
        shipment_id=doc.shipment_id,
        document_id=doc.id,
        details={**summary, "pipeline_version": PIPELINE_VERSION, "fixture": True},
    )
    session.commit()


def review_fixtures(target_url: str, chosen: dict[str, str]) -> None:
    from cargomind.db.enums import ExceptionStatus, FieldKind
    from cargomind.db.models import Document, ExtractedField, ShipmentException
    from cargomind.db.session import make_engine, make_session_factory
    from cargomind.services import review

    by_bundle = {bundle: sid for sid, bundle in chosen.items()}
    for needed in ("dev-01", "dev-02"):
        if needed not in by_bundle:
            _refuse(f"--review-fixtures needs {needed} among the bundles")
    with make_session_factory(make_engine(target_url))() as session:

        def doc(bundle: str, name: str) -> Any:
            return session.scalars(
                select(Document).where(
                    Document.shipment_id == by_bundle[bundle], Document.original_filename == name
                )
            ).one()

        # dev-02: a human correction, then a replayed run -> an AI proposal shown separately.
        invoice = doc("dev-02", "doc3.pdf")
        gross = session.scalars(
            select(ExtractedField).where(
                ExtractedField.document_id == invoice.id,
                ExtractedField.field_path == "gross_weight",
                ExtractedField.kind == FieldKind.extracted,
            )
        ).one()
        if gross.raw_value != "6,588.8":
            _refuse("dev-02 doc3.pdf gross_weight is not the recorded value this fixture expects")
        review.review_field(
            session,
            gross.id,
            FIXTURE_REVIEWER,
            "correct",
            "6,588.8 kg",
            "Unit added from the document (fixture).",
        )
        _replay(session, invoice)

        # dev-01: approved, then a document finalized again -> the approval is removed.
        sid = by_bundle["dev-01"]
        for exc in session.scalars(
            select(ShipmentException).where(
                ShipmentException.shipment_id == sid,
                ShipmentException.status == ExceptionStatus.open,
            )
        ).all():
            review.review_exception(session, exc.id, FIXTURE_REVIEWER, "in_review", None, None)
            review.review_exception(
                session,
                exc.id,
                FIXTURE_REVIEWER,
                "dismissed",
                None,
                "Fixture: page not needed for this check.",
            )
        review.approve_shipment(session, sid, FIXTURE_REVIEWER, "Fixture approval.")
        _replay(session, doc("dev-01", "doc1.pdf"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True, help="new, empty scratch directory")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--bundles", default=",".join(DEFAULT_BUNDLES))
    parser.add_argument(
        "--review-fixtures",
        action="store_true",
        help="also make the review states the Playwright suite needs (see the module docstring)",
    )
    args = parser.parse_args()
    result = seed(args.out, args.source.resolve(), args.bundles.split(","))
    if args.review_fixtures:
        review_fixtures(result["url"], result["chosen"])
        print("review fixtures: dev-02 proposal and source changes; dev-01 approval removed")
    print(f"seeded {result['shipments']} synthetic-example shipments into {args.out}")
    rows: dict[str, int] = result["rows"]
    for name, n in rows.items():
        if n:
            print(f"  {name}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
