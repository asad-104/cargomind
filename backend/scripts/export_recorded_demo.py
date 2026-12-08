"""Export the recorded no-key demo: static API snapshots from recorded evaluation runs.

Spec AC-48 to AC-50; ADR 0042. The recorded frontend build (`make demo-build`) serves
these files instead of `/api/v1`; it never calls the API or any model.

What it does:
1. **Copy recorded results.** A few bundles are copied from the full-workflow arm (A) of
   recorded evaluation runs into a SCRATCH database (dev pass 3 for dev bundles, heldout-1
   for held-out bundles). Copied per shipment: documents, pages, jobs, extracted fields,
   validation, reconciliation, exceptions and audit events, exactly as the run wrote them,
   plus the uploaded files. Each shipment gets one `synthetic_example_seeded` audit event
   naming its bundle and source run, so the app labels it "Synthetic example".
2. **Refuse anything that is not recorded.** The export stops if any of these fails:
   - the run directory has no run record, its arm A is not complete, or the run was made
     from a dirty tree;
   - a bundle has no recorded result in that run;
   - a stored file differs from its dataset file (SHA-256);
   - an extracted value has no successful recorded model call in the run for the same
     document, page, provider, model, version and prompt version;
   - a value is human-reviewed, or a review action or fixture event is present (a recorded
     run contains none).
   Nothing is invented: no fixture, no fake model output, no edited value.
3. **Snapshot the real API.** The real FastAPI app serves the scratch database in-process
   (no worker, no model configured, an empty usage ledger), and every GET the frontend
   makes for these shipments is saved as it answers. The full unfiltered lists are saved
   per scope, so the recorded data source can apply the same filters as the server. A set
   of filtered answers is also saved as probes (`frontend/recorded/probes.json`, not
   published): a frontend test checks that the recorded filters reproduce them exactly.
4. **Provenance.** `manifest.json` records the generator, the git commit, and for each
   source run its run record (commit, manifest hash, model, versions), each bundle and
   document (SHA-256), the response-cache keys of the recorded answers and the model
   versions the provider returned.

Output (replaced on each run; only a directory this script wrote is replaced):
  frontend/recorded/public/recorded/{index.json,manifest.json,r/*}   (published)
  frontend/recorded/probes.json                                     (tests only)

Usage (repo root; no network, no model):
  PYTHONPATH=backend/src backend/.venv/bin/python backend/scripts/export_recorded_demo.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select

from cargomind.db.models import Base
from cargomind.services.summaries import SYNTHETIC_EVENT

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
RUNS = REPO / "eval" / "runs"
DATASETS = REPO / "eval" / "datasets"
OUT = REPO / "frontend" / "recorded"
MARKER = "cargomind-recorded-demo"
GENERATOR = "export_recorded_demo-v1"
#: (run, bundles). dev-02 text layer; dev-08 scanned pages; ho-04 containers, net over gross
#: and a scan; ho-09 prompt injection and a scan; ho-11 clean; ho-20 two-page documents.
DEFAULT_SOURCES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("dev-pass-3", ("dev-02", "dev-08")),
    ("heldout-1", ("ho-04", "ho-09", "ho-11", "ho-20")),
)
SKIP_TABLES = {"response_cache", "alembic_version", "model_calls", "review_actions"}
#: Model calls whose answer was used (a cache hit replays a recorded answer).
USED = {"succeeded", "cache_hit"}
#: Widths of page images saved; the recorded build picks the nearest (DocumentPane WIDTHS).
IMAGE_WIDTHS = (1600,)
#: The API's maximum page size (api/v1 routes `Limit`).
PAGE = 200
#: Lists the recorded data source filters itself: path → filter params (all optional).
FILTERED = {
    "/shipment-summaries": ("status", "q"),
    "/exception-rows": ("shipment_id", "status", "severity", "q"),
    "/activity": ("shipment_id", "event_type", "actor"),
    "/document-rows": ("status", "doc_type", "q"),
    "/review-queue": ("shipment_id", "kind"),
}


class Refused(SystemExit):
    def __init__(self, message: str) -> None:
        super().__init__(f"refusing: {message}")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def request_key(url: str) -> str:
    """`/path?sorted query`: the same normalisation as the frontend (recorded/keys.ts)."""
    parts = urlsplit(url)
    query = sorted(parse_qsl(parts.query, keep_blank_values=True))
    return parts.path + (f"?{urlencode(query)}" if query else "")


# --- 1 and 2: copy and check ---------------------------------------------------------------


def _migrate(url: str) -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")


def run_record(run: str) -> dict[str, Any]:
    run_dir = RUNS / run
    records = sorted(run_dir.glob("run-*.json"))
    if not records:
        raise Refused(f"{run} has no run record; only recorded evaluation runs are exported")
    record: dict[str, Any] = json.loads(records[-1].read_text())
    status = json.loads((run_dir / "status.json").read_text())
    if status.get("A", {}).get("state") != "complete":
        raise Refused(f"{run}: arm A is not complete")
    if record.get("git_dirty"):
        raise Refused(f"{run} was made from a dirty tree")
    return record


def _rows(conn: Any, table: Any, ids: dict[str, set[str]]) -> list[dict[str, Any]]:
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


def copy_run(
    run: str, bundles: Iterable[str], target_url: str, uploads: Path
) -> list[dict[str, Any]]:
    """Copy `bundles` from run `run` (arm A) into the target; return provenance per bundle."""
    record = run_record(run)
    source = RUNS / run / "A"
    split = record["split"]
    t = Base.metadata.tables
    shipments, documents, jobs = t["shipments"], t["documents"], t["processing_jobs"]
    fields, calls, cache = t["extracted_fields"], t["model_calls"], t["response_cache"]
    audit, reviews = t["audit_events"], t["review_actions"]
    out: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        for db_file in source.glob("eval.db*"):
            # Read a copy; the run directory is never written.
            shutil.copy2(db_file, Path(tmp) / db_file.name)
        src = create_engine(f"sqlite:///{Path(tmp) / 'eval.db'}")
        dst = create_engine(target_url)
        with src.connect() as s, dst.begin() as d:
            for bundle in bundles:
                if not (RUNS / run / "A" / "bundles" / f"{bundle}.json").is_file():
                    raise Refused(f"{bundle} has no recorded result in {run}")
                dataset = DATASETS / split / bundle
                row = s.execute(
                    select(shipments.c.id)
                    .where(shipments.c.name == bundle)
                    .order_by(shipments.c.created_at.desc())
                ).first()
                if row is None or not dataset.is_dir():
                    raise Refused(f"{bundle} is not in {run} or in the {split} dataset")
                sid = row[0]
                docs = s.execute(select(documents).where(documents.c.shipment_id == sid)).all()
                doc_ids = {x.id for x in docs}
                ids = {
                    "shipment": {sid},
                    "document": doc_ids,
                    "job": set(s.scalars(select(jobs.c.id).where(jobs.c.document_id.in_(doc_ids)))),
                }
                if s.scalar(select(reviews.c.id).where(reviews.c.shipment_id == sid)):
                    raise Refused(f"{bundle}: review actions are not part of a recorded run")
                if s.scalar(
                    select(audit.c.id).where(
                        audit.c.shipment_id == sid,
                        audit.c.event_type.in_(["fixture_simulated_failure", SYNTHETIC_EVENT]),
                    )
                ):
                    raise Refused(f"{bundle}: fixture or seed events in the source")
                used = {
                    (c.document_id, c.page, c.provider, c.model, c.model_version, c.prompt_version)
                    for c in s.execute(
                        select(calls).where(
                            calls.c.document_id.in_(doc_ids), calls.c.status.in_(USED)
                        )
                    )
                }
                for f in s.execute(select(fields).where(fields.c.document_id.in_(doc_ids))):
                    if f.review_status != "unreviewed" or f.human_value is not None:
                        raise Refused(f"{bundle}: a value was reviewed by a person")
                    prov = (
                        f.document_id,
                        f.page_number,
                        f.provider,
                        f.model,
                        f.model_version,
                        f.prompt_version,
                    )
                    if prov not in used:
                        raise Refused(f"{bundle}: a value has no recorded model call")
                manifest_docs = []
                for x in docs:
                    stored = (source / "data" / "uploads" / x.stored_name).read_bytes()
                    original = (dataset / x.original_filename).read_bytes()
                    if _sha(stored) != x.sha256 or _sha(original) != x.sha256:
                        raise Refused(f"{bundle}: a stored file differs from its dataset file")
                    shutil.copy2(source / "data" / "uploads" / x.stored_name, uploads)
                    doc_calls = s.execute(
                        select(calls.c.model_version, calls.c.prompt_version).where(
                            calls.c.document_id == x.id, calls.c.status.in_(USED)
                        )
                    ).all()
                    manifest_docs.append(
                        {
                            "file": x.original_filename,
                            "sha256": x.sha256,
                            "pages": x.page_count,
                            "response_cache_keys": sorted(
                                s.scalars(
                                    select(cache.c.cache_key).where(
                                        cache.c.document_sha256 == x.sha256
                                    )
                                )
                            ),
                            "model_versions": sorted({c.model_version for c in doc_calls}),
                            "prompt_versions": sorted({c.prompt_version for c in doc_calls}),
                        }
                    )
                for table in Base.metadata.sorted_tables:
                    if table.name in SKIP_TABLES:
                        continue
                    rows = _rows(s, table, ids)
                    if rows:
                        d.execute(table.insert(), rows)
                out.append(
                    {
                        "bundle": bundle,
                        "split": split,
                        "shipment_id": sid,
                        "documents": manifest_docs,
                    }
                )
    return out


def label(target_url: str, bundles: list[dict[str, Any]], run: str) -> None:
    """One `synthetic_example_seeded` event per shipment. Its ID and time are derived from
    the source run, not the clock, so re-exporting unchanged inputs gives identical files:
    the ID is a hash of run and bundle, the time one second after the shipment's last
    recorded event."""
    from sqlalchemy import func

    from cargomind.db.models import AuditEvent
    from cargomind.db.session import make_engine, make_session_factory
    from cargomind.services import audit

    with make_session_factory(make_engine(target_url))() as session:
        for b in bundles:
            last = session.scalar(
                select(func.max(AuditEvent.created_at)).where(
                    AuditEvent.shipment_id == b["shipment_id"]
                )
            )
            if last is None:
                raise Refused(f"{b['bundle']}: no recorded audit event to date the label by")
            event = audit.record(
                session,
                SYNTHETIC_EVENT,
                actor="recorded-demo-export",
                shipment_id=b["shipment_id"],
                entity_type="shipment",
                entity_id=b["shipment_id"],
                details={"bundle": b["bundle"], "source_run": f"eval/runs/{run}/A"},
            )
            event.id = _sha(f"{GENERATOR}:{run}:{b['bundle']}:label".encode())[:32]
            event.created_at = last + timedelta(seconds=1)
        session.commit()


# --- 3: snapshot the real API ----------------------------------------------------------------


class Snapshot:
    def __init__(self, client: Any, out: Path) -> None:
        self.client = client
        self.files = out / "public" / "recorded" / "r"
        self.files.mkdir()
        self.index: dict[str, dict[str, str]] = {}
        self.bases: dict[str, dict[str, str]] = {p: {} for p in FILTERED}
        self.probes: list[dict[str, Any]] = []

    def _save(self, data: bytes, media: str) -> str:
        ext = {"application/json": "json", "image/png": "png", "image/webp": "webp"}.get(
            media.split(";")[0], "bin"
        )
        name = f"{_sha(data)[:24]}.{ext}"
        (self.files / name).write_bytes(data)
        return name

    def get(self, url: str) -> Any:
        key = request_key(url)
        if key in self.index:
            return json.loads((self.files / self.index[key]["file"]).read_bytes())
        r = self.client.get(f"/api/v1{url}")
        if r.status_code != 200:
            raise SystemExit(f"GET {url}: HTTP {r.status_code}")
        media = r.headers.get("content-type", "application/json")
        entry = {"file": self._save(r.content, media), "type": media.split(";")[0]}
        disposition = r.headers.get("content-disposition")
        if disposition:
            entry["disposition"] = disposition
        self.index[key] = entry
        return r.json() if media.startswith("application/json") else None

    def base(self, path: str, scope: str | None) -> dict[str, Any]:
        """Every item of a list (all pages), for the recorded filters."""
        params: dict[str, Any] = {"limit": PAGE, "offset": 0}
        if scope:
            params["shipment_id"] = scope
        first: dict[str, Any] | None = None
        items: list[Any] = []
        while True:
            r = self.client.get(f"/api/v1{path}", params=params)
            if r.status_code != 200:
                raise SystemExit(f"GET {path}: HTTP {r.status_code}")
            body = r.json()
            first = first or body
            items += body["items"]
            if len(items) >= body["total"] or not body["items"]:
                break
            params["offset"] += PAGE
        if first is None:
            raise SystemExit(f"GET {path}: no answer")
        whole = {**first, "items": items}
        if "offset" in whole:
            whole["offset"] = 0
        data = json.dumps(whole, separators=(",", ":")).encode()
        self.bases[path][scope or ""] = self._save(data, "application/json")
        return whole

    def probe(self, url: str) -> None:
        r = self.client.get(f"/api/v1{url}")
        if r.status_code != 200:
            raise SystemExit(f"probe {url}: HTTP {r.status_code}")
        self.probes.append({"key": request_key(url), "body": r.json()})


def crawl(snap: Snapshot, shipment_ids: list[str]) -> None:
    for url in (
        "/health",
        "/usage",
        "/overview",
        "/queue",
        "/jobs?status=failed&limit=3",
        "/jobs?status=queued&limit=6",
        "/shipments?limit=6",
        "/audit?limit=8",
    ):
        snap.get(url)
    for path in FILTERED:
        snap.base(path, None)
    for sid in shipment_ids:
        for suffix in (
            "",
            "/summary",
            "/queue",
            "/validations",
            "/reconciliation",
            "/reconciliation-matrix",
            "/approval",
        ):
            snap.get(f"/shipments/{sid}{suffix}")
        for fmt in ("json", "csv"):
            snap.get(f"/shipments/{sid}/export?format={fmt}")
        for path in ("/exception-rows", "/activity", "/review-queue"):
            snap.base(path, sid)
        rows = snap.base("/exception-rows", sid)
        for e in rows["items"]:
            snap.get(f"/exceptions/{e['id']}/detail")
        docs = [d for d in snap.base("/document-rows", None)["items"] if d["shipment_id"] == sid]
        for doc in docs:
            did = doc["id"]
            snap.get(f"/documents/{did}")
            pages = snap.get(f"/documents/{did}/pages")
            for p in range(1, int(pages["page_count"]) + 1):
                snap.get(f"/documents/{did}/pages/{p}/text")
                snap.get(f"/documents/{did}/pages/{p}/thumbnail")
                for w in IMAGE_WIDTHS:
                    snap.get(f"/documents/{did}/pages/{p}/image?width={w}")
            for f in snap.get(f"/documents/{did}/fields"):
                snap.get(f"/fields/{f['id']}/evidence")
                snap.get(f"/fields/{f['id']}/history")


def probes(snap: Snapshot, shipment_ids: list[str]) -> None:
    """Filtered answers of the real API, to test the recorded filters against."""
    one = shipment_ids[0]
    for url in (
        "/shipment-summaries?limit=200&status=needs_review",
        "/shipment-summaries?limit=200&q=HO-",
        "/shipment-summaries?limit=200&q=dev&status=needs_review",
        "/exception-rows?limit=200&status=open&status=in_review",
        "/exception-rows?limit=200&severity=high",
        "/exception-rows?limit=200&q=container",
        "/exception-rows?limit=200&q=doc1.pdf&status=open",
        f"/exception-rows?limit=200&shipment_id={one}&status=open&status=in_review",
        f"/exception-rows?limit=200&shipment_id={one}&q=weight",
        "/activity?limit=200&event_type=exception_created",
        "/activity?limit=200&actor=recorded-demo-export",
        f"/activity?limit=200&shipment_id={one}&event_type=document_classified",
        "/document-rows?limit=200&status=processed",
        "/document-rows?limit=200&doc_type=bill_of_lading",
        "/document-rows?limit=200&q=doc2",
        "/document-rows?limit=200&q=ho-0&doc_type=commercial_invoice",
        "/review-queue?limit=1",
        "/review-queue?limit=200&kind=uncertain_field",
        f"/review-queue?limit=200&shipment_id={one}",
        f"/review-queue?limit=200&kind=needs_review&shipment_id={one}",
    ):
        snap.probe(url)


# --- main --------------------------------------------------------------------------------------


#: Modules whose answers read the clock (found by exporting twice and comparing): the JSON
#: export's `generated_at` and the usage period. The export runs them on a fixed clock.
CLOCKED_MODULES = ("cargomind.services.export", "cargomind.services.reads")


def _as_of(target_url: str) -> datetime:
    """The snapshot's time: its latest recorded event (the last label), never the clock."""
    from sqlalchemy import func

    from cargomind.db.models import AuditEvent

    with create_engine(target_url).connect() as conn:
        latest = conn.scalar(select(func.max(AuditEvent.__table__.c.created_at)))
    if latest is None:
        raise Refused("no recorded event to date the snapshot by")
    when = latest if isinstance(latest, datetime) else datetime.fromisoformat(str(latest))
    return when.replace(tzinfo=UTC) if when.tzinfo is None else when.astimezone(UTC)


@contextmanager
def _clock(as_of: datetime) -> Iterator[None]:
    """`datetime.now()` returns `as_of` in the clocked modules while the API is snapshotted."""
    import importlib

    class Fixed(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
            return as_of.astimezone(tz) if tz else as_of.replace(tzinfo=None)

    modules = [importlib.import_module(m) for m in CLOCKED_MODULES]
    saved = [m.datetime for m in modules]
    try:
        for m in modules:
            m.datetime = Fixed  # type: ignore[attr-defined]
        yield
    finally:
        for m, original in zip(modules, saved, strict=True):
            m.datetime = original  # type: ignore[attr-defined]


def _replace_out(out: Path) -> None:
    """Only a directory this script wrote is replaced."""
    if out.exists() and not any(out.iterdir()):
        out.rmdir()
    if out.exists():
        manifest = out / "public" / "recorded" / "manifest.json"
        if not manifest.is_file() or json.loads(manifest.read_text()).get("kind") != MARKER:
            raise Refused(f"{out} exists and was not written by this script")
        shutil.rmtree(out)
    marker = out / "public" / "recorded"
    marker.mkdir(parents=True)
    (marker / "manifest.json").write_text(json.dumps({"kind": MARKER, "complete": False}))


def export(out: Path, sources: tuple[tuple[str, tuple[str, ...]], ...]) -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from cargomind.config import Settings
    from cargomind.main import create_app

    _replace_out(out)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        uploads = root / "data" / "uploads"
        uploads.mkdir(parents=True)
        (root / "data" / "tmp").mkdir()
        url = f"sqlite:///{root / 'demo.db'}"
        _migrate(url)
        manifest_sources = []
        shipment_ids: list[str] = []
        for run, bundles in sources:
            record = run_record(run)
            copied = copy_run(run, bundles, url, uploads)
            label(url, copied, run)
            shipment_ids += [b["shipment_id"] for b in copied]
            manifest_sources.append(
                {
                    "run_id": run,
                    "arm": "A",
                    "split": record["split"],
                    "run_git_commit": record["git_commit"],
                    "dataset_manifest_sha256": record["manifest_overall_sha256"],
                    "models": record.get("models"),
                    "bundles": copied,
                }
            )
        # No .env and no key: no model is configured, so the app makes no network request
        # (not even the startup models.list check).
        settings = Settings(
            _env_file=None,
            app_env="test",
            database_url=url,
            data_dir=root / "data",
            usage_ledger_path=root / "usage-ledger.db",
            worker_enabled=False,
            gemini_api_key=None,
            mistral_api_key=None,
            api_rate_limit_per_min=1_000_000,
        )
        if settings.model_configured:
            raise Refused("a model is configured; the export must run without a key")
        as_of = _as_of(url)
        with _clock(as_of), TestClient(create_app(settings, configure_logs=False)) as client:
            snap = Snapshot(client, out)
            crawl(snap, shipment_ids)
            probes(snap, shipment_ids)
    published = out / "public" / "recorded"
    index = {"keys": snap.index, "bases": snap.bases}
    (published / "index.json").write_text(json.dumps(index, sort_keys=True, indent=0))
    manifest = {
        "kind": MARKER,
        "generator": GENERATOR,
        # Deterministic: the same inputs and the same script give byte-identical files.
        "generator_sha256": _sha(Path(__file__).read_bytes()),
        "as_of": as_of.isoformat().replace("+00:00", "Z"),
        "note": (
            "Real recorded outputs of the full workflow (arm A) on synthetic evaluation "
            "documents. No model is called and no value was edited or invented."
        ),
        "sources": manifest_sources,
        "files": len(list((published / "r").iterdir())),
    }
    (published / "manifest.json").write_text(json.dumps(manifest, indent=1))
    (out / "probes.json").write_text(json.dumps(snap.probes, indent=0, sort_keys=True))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Export the recorded no-key demo")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    manifest = export(args.out, DEFAULT_SOURCES)
    size = sum(f.stat().st_size for f in args.out.rglob("*") if f.is_file())
    bundles = sum(len(s["bundles"]) for s in manifest["sources"])
    print(f"exported {bundles} bundles, {manifest['files']} files, {size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
