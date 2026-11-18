"""Evaluation workspace: a private SQLite database migrated with the production migrations,
and the production services for normalization, validation, reconciliation and exceptions.

Every arm is scored through the same path: field values are saved with
`results.save_page_fields` and each document is finalized with
`results.finalize_document`, exactly as the app does after extraction. Predictions are
read back from the exceptions with the frozen rule-to-key table (eval/keys.py).
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select

from cargomind.config import Settings
from cargomind.db.enums import (
    DetectedFileType,
    DocumentStatus,
    DocumentType,
    ReconciliationStatus,
)
from cargomind.db.models import (
    Document,
    ExtractedField,
    ReconciliationResult,
    Shipment,
    ShipmentException,
)
from cargomind.db.session import make_engine, make_session_factory
from cargomind.pipeline import exceptions as exc_rules
from cargomind.pipeline.reconciliation import ReconciliationConfig
from cargomind.pipeline.validation import ValidationConfig
from cargomind.services import results
from cargomind.services.container import Container
from cargomind.services.results import FlatValue, Provenance
from cargomind.services.versions import PIPELINE_VERSION
from eval.keys import Key, predicted_keys

BACKEND = Path(__file__).resolve().parents[1] / "backend"


def migrate(database_url: str) -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


def offline_settings(root: Path, **overrides: Any) -> Settings:
    """Settings for offline scoring: no .env, no model, local data under `root`."""
    values: dict[str, Any] = {
        "app_env": "test",
        "data_dir": root / "data",
        "database_url": f"sqlite:///{root / 'eval.db'}",
        "worker_enabled": False,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@dataclass
class DocInput:
    """One document's extracted values, page by page (pages are 1-based)."""

    doc_id: str
    doc_type: str
    file: Path
    pages: list[list[FlatValue]]
    page_texts: list[str | None]  # independent text for excerpt verification per page
    #: Pages with no usable answer → reason. Scored like A: a page-extraction-failure
    #: exception, so absent fields there are Not comparable, never Missing value (B1).
    failed_pages: dict[int, str] = field(default_factory=dict)


@dataclass
class Scored:
    bundle_id: str
    shipment_id: str
    predicted: set[Key]
    exceptions: int
    needs_review: int
    reconciliation_results: int
    fields: int
    uncertain_fields: int
    excerpt_verified: int
    by_doc_db_id: dict[str, str] = field(default_factory=dict)


class Workspace:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        migrate(settings.database_url)
        engine = make_engine(settings.database_url)
        from cargomind.adapters.storage.local import LocalStorage

        storage = LocalStorage(settings.uploads_dir, settings.tmp_dir)
        storage.ensure_dirs()
        self.container = Container(
            settings=settings,
            engine=engine,
            session_factory=make_session_factory(engine),
            storage=storage,
        )
        self.vcfg = ValidationConfig(
            settings.validation_line_tolerance, settings.validation_total_tolerance_per_line
        )
        self.rcfg = ReconciliationConfig(settings.reconciliation_weight_relative_tolerance)

    def new_shipment(self, name: str) -> str:
        with self.container.session() as s:
            row = Shipment(name=name, reference=name)
            s.add(row)
            s.commit()
            return row.id

    def score_values(self, bundle_id: str, docs: list[DocInput], prov: Provenance) -> Scored:
        """Save values, finalize every document, read back predictions and review load."""
        shipment_id = self.new_shipment(bundle_id)
        names: dict[str, str] = {}
        with self.container.session() as s:
            for d in docs:
                data = d.file.read_bytes()
                row = Document(
                    shipment_id=shipment_id,
                    original_filename=d.file.name,
                    stored_name=secrets.token_hex(16),
                    detected_type=DetectedFileType.pdf,
                    size_bytes=len(data),
                    sha256=hashlib.sha256(data).hexdigest(),
                    page_count=len(d.pages),
                    status=DocumentStatus.processed,
                    doc_type=DocumentType(d.doc_type),
                )
                s.add(row)
                s.flush()
                names[row.id] = d.doc_id
                for page, values in enumerate(d.pages, start=1):
                    results.save_page_fields(s, row, page, d.page_texts[page - 1], values, prov)
                results.create_exceptions(
                    s,
                    shipment_id,
                    [
                        exc_rules.page_failure(row.id, p, r)
                        for p, r in sorted(d.failed_pages.items())
                    ],
                )
            s.commit()
        return self.finalize_and_score(bundle_id, shipment_id, names)

    def finalize_and_score(self, bundle_id: str, shipment_id: str, names: dict[str, str]) -> Scored:
        with self.container.session() as s:
            for doc_db_id in names:
                row = s.get(Document, doc_db_id)
                assert row is not None  # noqa: S101
                results.finalize_document(s, row, PIPELINE_VERSION, self.vcfg, self.rcfg)
            s.commit()
        return self.score(bundle_id, shipment_id, names)

    def score(self, bundle_id: str, shipment_id: str, names: dict[str, str]) -> Scored:
        with self.container.session() as s:
            predicted = predicted_keys(s, shipment_id, names, PIPELINE_VERSION)
            exceptions = s.scalar(
                select(func.count())
                .select_from(ShipmentException)
                .where(
                    ShipmentException.shipment_id == shipment_id,
                    ShipmentException.source_changed.is_(False),
                )
            )
            rec = s.scalars(
                select(ReconciliationResult.status).where(
                    ReconciliationResult.shipment_id == shipment_id,
                    ReconciliationResult.pipeline_version == PIPELINE_VERSION,
                )
            ).all()
            rows = s.scalars(
                select(ExtractedField).where(
                    ExtractedField.document_id.in_(list(names)),
                    ExtractedField.raw_value.is_not(None),
                )
            ).all()
        return Scored(
            bundle_id=bundle_id,
            shipment_id=shipment_id,
            predicted=predicted,
            exceptions=int(exceptions or 0),
            needs_review=sum(1 for r in rec if r == ReconciliationStatus.needs_review),
            reconciliation_results=len(rec),
            fields=len(rows),
            uncertain_fields=sum(1 for r in rows if r.uncertain),
            excerpt_verified=sum(1 for r in rows if r.excerpt_verified),
            by_doc_db_id=names,
        )
