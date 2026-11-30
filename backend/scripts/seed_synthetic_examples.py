"""Seed a SCRATCH database with real recorded dev-pass results for a few DEV bundles.

Screenshots and manual viewing of the Shipments screens need populated data. This script
copies real, recorded outputs; it invents nothing and calls no model:

- Source: a dev-pass run of arm A (default `eval/runs/dev-pass-3/A`): its database is a
  CargoMind database written by the real pipeline during the run. It is read from a
  temporary COPY; the run directory is never written.
- Only DEV bundles (`dev-NN`, present in eval/datasets/dev). Held-out data is never read.
- Each stored file is checked against its dev dataset file by SHA-256.
- Copied per shipment: the shipment, its documents, pages, jobs, extracted fields,
  validation, reconciliation, exceptions, review actions and audit events. Model-call
  records are NOT copied: those calls were made by an evaluation run, not by this app, and
  the app's startup import into the shared usage ledger (ADR 0041) would count them as app
  calls. The response cache (raw model output) is not copied either, except for the
  failure fixture below.
- Each seeded shipment gets one `synthetic_example_seeded` audit event naming its bundle and
  source run. The UI labels such shipments "Synthetic example"; nothing else creates that
  event.
- The target must be a new, empty directory. The app's own database (data/cargomind.db) is
  refused.

Simulated failure fixture (always; dev pass 3 had no failed page): dev-15 is not copied.
Instead its four documents are uploaded and processed by the app's own pipeline with a
fake model adapter. Every page is answered from dev pass 3's recorded raw model output for
that page (copied into the response cache, so the gateway replays it), except doc2.pdf
page 1, which has no recorded answer: the fake adapter returns unusable output on every
attempt, so the page fails through the app's own retry-then-fail path. No field value is
invented. The shipment carries a `fixture_simulated_failure` audit event and the UI labels
it "Simulated failure (fixture)". The fixture's own model-call records are deleted
afterwards (they were never sent to a provider). An outage (HTTP 5xx) would pause the job
instead of failing a page (B2), so a paused job is not seeded: it would resume against the
real API in a live app.

Review fixtures (`--review-fixtures`, used by the Playwright suite only): states that need
a person's review and a second run, which no recorded run contains. They are made through
the app's own services, by a reviewer named "Fixture reviewer (seed script)", and each
replay is audited with `fixture: true`:

- dev-08 doc6.pdf (delivery instruction): the recorded AI read the destination as
  "Ningbo"; the page prints "Port Antwerp, Belgium". The fixture reviewer corrects it to
  the printed value; the page's recorded AI values are then saved again and the document
  finalized, as a reprocess would. The recorded value differs from the human one, so it
  becomes a separate AI proposal (and its Low exception); the destination mismatches it
  caused are flagged source_changed.
- dev-01: its open exceptions are dismissed with a fixture reason, the shipment is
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
DEFAULT_SOURCE = REPO / "eval" / "runs" / "dev-pass-3" / "A"
#: dev-02 text-layer pages; dev-08 scanned (OCR) pages; dev-01 a three-page document;
#: dev-16 multi-page scans; dev-14. dev-15 is the simulated failure fixture (not copied).
DEFAULT_BUNDLES = ("dev-01", "dev-02", "dev-08", "dev-14", "dev-16")
FAILURE_BUNDLE = "dev-15"
#: The fixture's throwaway usage ledger (in the target directory; deleted after the fixture).
FIXTURE_LEDGER = "fixture-usage-ledger.db"
#: The page with no recorded answer: the fake model's unusable output fails it.
FAILURE_PAGE = ("doc2.pdf", 1)
APP_DATA = (REPO / "data").resolve()
SKIP_TABLES = {"response_cache", "alembic_version", "model_calls"}
PRIMARY = "gemini-3.5-flash-lite"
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
    for bundle in [*bundles, FAILURE_BUNDLE]:
        if not _BUNDLE.fullmatch(bundle) or not (DEV / bundle).is_dir():
            _refuse(f"{bundle!r} is not a DEV bundle")
    if FAILURE_BUNDLE in bundles:
        _refuse(f"{FAILURE_BUNDLE} is the simulated failure fixture; it is not copied")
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
    failure_fixture(out, source, target_url)
    return {"shipments": len(chosen) + 1, "rows": copied, "chosen": chosen, "url": target_url}


def _failure_settings(out: Path, target_url: str) -> Any:
    """App settings for the fixture run: defaults (the frozen evaluation values), no .env, a
    configured-looking primary model so the gateway replays the recorded answers. The key
    is a placeholder: the adapter is the in-process fake, nothing is sent anywhere."""
    from cargomind.config import Settings

    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=target_url,
        data_dir=out / "data",
        # The fixture's fake calls go to a throwaway ledger, deleted afterwards: they never
        # reached a provider, so they are not usage (ADR 0041).
        usage_ledger_path=out / FIXTURE_LEDGER,
        worker_enabled=False,
        ai_provider="gemini",
        gemini_api_key="fixture-offline-no-network",
        gemini_primary_model=PRIMARY,
        gemini_primary_verified_version=PRIMARY,
        gemini_primary_listed_version="fixture",
        gemini_fallback_model="",
        gemini_second_arm_model="",
        model_rate_limit_rps=1000.0,
        model_backoff_base_seconds=0.001,
        model_backoff_cap_seconds=0.01,
        page_image_route="image",
    )


def _failure_uploads(
    container: Any, settings: Any, storage: Any, files: list[Path], recorded: list[Any]
) -> None:
    from cargomind.db.models import ResponseCache
    from cargomind.services import ingestion, shipments

    with container.session() as session:
        session.execute(ResponseCache.__table__.insert(), recorded)
        made = shipments.create_shipment(session, FAILURE_BUNDLE, FAILURE_BUNDLE, None)
        for f in files:
            sink = ingestion.UploadSink(storage, settings.max_upload_bytes)
            sink.write(f.read_bytes())
            ingestion.ingest(session, settings, storage, str(made["id"]), sink, f.name)
        session.commit()


def failure_fixture(out: Path, source: Path, target_url: str) -> None:
    """dev-15 through the app's own pipeline: recorded answers replayed from the response
    cache, one page failed by the fake adapter's unusable output (see the docstring)."""
    from cargomind.adapters.model.base import ChatRequest, ChatResult
    from cargomind.adapters.model.fake import FakeModelAdapter
    from cargomind.adapters.storage.local import LocalStorage
    from cargomind.db.models import Document, ModelCall, ResponseCache, Shipment
    from cargomind.db.session import make_engine, make_session_factory
    from cargomind.services import audit, queue
    from cargomind.services.container import Container
    from cargomind.services.job_outcomes import JobContext, Paused, Succeeded
    from cargomind.services.model_gateway import ModelGateway
    from cargomind.services.processing import PipelineHandler
    from cargomind.services.summaries import SIMULATED_FAILURE_EVENT

    settings = _failure_settings(out, target_url)
    engine = make_engine(target_url)
    storage = LocalStorage(settings.uploads_dir, settings.tmp_dir)
    container = Container(
        settings=settings,
        engine=engine,
        session_factory=make_session_factory(engine),
        storage=storage,
    )
    folder = DEV / FAILURE_BUNDLE
    files = sorted(folder.glob("doc*.pdf"))
    shas = {f.name: _sha(f) for f in files}
    failed_sha = shas[FAILURE_PAGE[0]]

    # The recorded raw answers for these documents (dev pass 3), minus the failure page.
    with tempfile.TemporaryDirectory() as tmp:
        for f in source.glob("eval.db*"):
            shutil.copy2(f, Path(tmp) / f.name)
        src = create_engine(f"sqlite:///{Path(tmp) / 'eval.db'}")
        cache = Base.metadata.tables["response_cache"]
        with src.connect() as s:
            recorded = [
                dict(r._mapping)
                for r in s.execute(
                    select(cache).where(cache.c.document_sha256.in_(set(shas.values())))
                )
                if not (r.document_sha256 == failed_sha and r.page == FAILURE_PAGE[1])
            ]
    if not recorded:
        _refuse(f"no recorded answers for {FAILURE_BUNDLE} in {source}")

    def unusable(request: ChatRequest) -> ChatResult:
        # Simulated failure: output that is not the requested JSON, on every attempt.
        return ChatResult("simulated failure (fixture): not JSON", 10, 8, PRIMARY, "STOP")

    fake = FakeModelAdapter(unusable, provider="gemini", model_id=PRIMARY)
    gateway = ModelGateway(fake, settings, container.session_factory)
    handler = PipelineHandler(container, lambda: gateway, model_id=PRIMARY)
    # The shipment and the uploads are made by this script, not by a person in the app: the
    # services' "user" actor is recorded as "seed-script" (audit events are append-only, so
    # this is set when they are written).
    real_record = audit.record

    def seed_record(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("actor") == "user":
            kwargs["actor"] = "seed-script"
        return real_record(*args, **kwargs)

    audit.record = seed_record  # type: ignore[assignment]
    try:
        _failure_uploads(container, settings, storage, files, recorded)
    finally:
        audit.record = real_record  # type: ignore[assignment]
    with container.session() as session:
        sid = session.scalars(select(Shipment.id).where(Shipment.name == FAILURE_BUNDLE)).one()
    while True:
        with container.session() as session:
            claimed = queue.claim_next(session)
        if claimed is None:
            break
        outcome = handler(JobContext(claimed.job_id, claimed.document_id, claimed.attempts))
        with container.session() as session:
            if isinstance(outcome, Succeeded):
                queue.mark_succeeded(session, claimed.job_id, claimed.document_id)
            elif isinstance(outcome, Paused):
                _refuse(f"failure fixture paused unexpectedly: {outcome.reason}")
            else:
                queue.mark_failed(session, claimed.job_id, claimed.document_id, outcome.error_code)
    with container.session() as session:
        # Fixture calls never reached a provider: they are not usage of this app.
        doc_ids = list(session.scalars(select(Document.id).where(Document.shipment_id == sid)))
        session.execute(ModelCall.__table__.delete().where(ModelCall.document_id.in_(doc_ids)))
        session.execute(ResponseCache.__table__.delete())
        for suffix in ("", "-wal", "-shm"):
            (out / f"{FIXTURE_LEDGER}{suffix}").unlink(missing_ok=True)
        for event, details in (
            (
                SYNTHETIC_EVENT,
                {"bundle": FAILURE_BUNDLE, "source_run": str(source.relative_to(REPO))},
            ),
            (
                SIMULATED_FAILURE_EVENT,
                {
                    "bundle": FAILURE_BUNDLE,
                    "failed_page": f"{FAILURE_PAGE[0]} p{FAILURE_PAGE[1]}",
                    "how": "fake adapter returned unusable output on every attempt",
                },
            ),
        ):
            audit.record(
                session,
                event,
                actor="seed-script",
                shipment_id=sid,
                entity_type="shipment",
                entity_id=sid,
                details=details,
            )
        session.commit()
    engine.dispose()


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
    for needed in ("dev-01", "dev-08"):
        if needed not in by_bundle:
            _refuse(f"--review-fixtures needs {needed} among the bundles")
    with make_session_factory(make_engine(target_url))() as session:

        def doc(bundle: str, name: str) -> Any:
            return session.scalars(
                select(Document).where(
                    Document.shipment_id == by_bundle[bundle], Document.original_filename == name
                )
            ).one()

        # dev-08: a human correction, then a replayed run -> an AI proposal shown separately.
        instruction = doc("dev-08", "doc6.pdf")
        destination = session.scalars(
            select(ExtractedField).where(
                ExtractedField.document_id == instruction.id,
                ExtractedField.field_path == "destination",
                ExtractedField.kind == FieldKind.extracted,
            )
        ).one()
        if destination.raw_value != "Ningbo":
            _refuse("dev-08 doc6.pdf destination is not the recorded value this fixture expects")
        review.review_field(
            session,
            destination.id,
            FIXTURE_REVIEWER,
            "correct",
            "Port Antwerp, Belgium",
            "Destination as printed on the delivery instruction (fixture).",
        )
        _replay(session, instruction)

        # dev-01: approved, then a document finalized again -> the approval is removed.
        sid = by_bundle["dev-01"]
        for exc in session.scalars(
            select(ShipmentException)
            .where(
                ShipmentException.shipment_id == sid,
                ShipmentException.status == ExceptionStatus.open,
            )
            # A fixed order, so the fixture's audit events (and screenshots) are the same on
            # every seed.
            .order_by(ShipmentException.created_at, ShipmentException.id)
        ).all():
            review.review_exception(session, exc.id, FIXTURE_REVIEWER, "in_review", None, None)
            review.review_exception(
                session,
                exc.id,
                FIXTURE_REVIEWER,
                "dismissed",
                None,
                "Fixture: dismissed to reach an approvable state (seed script).",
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
        print("review fixtures: dev-08 proposal and source changes; dev-01 approval removed")
    print(f"seeded {result['shipments']} synthetic-example shipments into {args.out}")
    rows: dict[str, int] = result["rows"]
    for name, n in rows.items():
        if n:
            print(f"  {name}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
