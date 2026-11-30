"""Shared fixtures: a migrated template DB copied per test, settings and API clients."""

from __future__ import annotations

import contextlib
import shutil
import sqlite3
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from cargomind.adapters.model.base import ModelAdapter
from cargomind.adapters.text.tesseract import OcrEngine
from cargomind.api.middleware import SlidingWindowLimiter
from cargomind.config import Settings
from cargomind.db.session import make_engine, make_session_factory
from cargomind.main import create_app
from cargomind.worker.handlers import Handler
from tests.helpers.fake_model import FakeOcr

BACKEND = Path(__file__).resolve().parents[1]


def alembic_config(db_path: Path) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture(autouse=True)
def _isolated_usage_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test gets its own usage ledger (ADR 0041); the real data/usage-ledger.db is
    never written by a test."""
    monkeypatch.setenv("USAGE_LEDGER_PATH", str(tmp_path / "usage-ledger.db"))


@pytest.fixture(scope="session")
def template_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("template") / "template.db"
    command.upgrade(alembic_config(path), "head")
    con = sqlite3.connect(path)
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.execute("PRAGMA journal_mode=DELETE")
    con.close()
    return path


SettingsFactory = Callable[..., Settings]


@pytest.fixture
def make_settings(tmp_path: Path, template_db: Path) -> SettingsFactory:
    def _make(**overrides: Any) -> Settings:
        db = tmp_path / "test.db"
        if not db.exists():
            shutil.copy(template_db, db)
        values: dict[str, Any] = {
            "app_env": "test",
            "data_dir": tmp_path / "data",
            "database_url": f"sqlite:///{db}",
            "worker_enabled": False,
            "worker_poll_seconds": 0.05,
            "cors_allowed_origins": ["http://localhost:5173"],
            "api_rate_limit_per_min": 100_000,
            "api_upload_rate_limit_per_min": 100_000,
            "max_upload_bytes": 1_000_000,
            "max_pdf_pages": 5,
            "max_image_pixels": 1_000_000,
            "pdf_parse_timeout_seconds": 20.0,
            "pdf_parse_memory_mb": 512,
            "pdf_decompression_limit_bytes": 2_000_000,
            "model_rate_limit_rps": 10_000.0,
            "model_backoff_base_seconds": 0.001,
            "model_backoff_cap_seconds": 0.01,
        }
        values.update(overrides)
        return Settings(_env_file=None, **values)

    return _make


@pytest.fixture
def settings(make_settings: SettingsFactory) -> Settings:
    return make_settings()


ClientFactory = Callable[..., TestClient]


@pytest.fixture
def client_factory(make_settings: SettingsFactory) -> Iterator[ClientFactory]:
    opened: list[TestClient] = []

    def _make(
        settings: Settings | None = None,
        *,
        handler: Handler | None = None,
        limiter: SlidingWindowLimiter | None = None,
        raise_server_exceptions: bool = True,
        configure_app: Callable[[FastAPI], None] | None = None,
        model_adapter: ModelAdapter | None = None,
        ocr_engine: OcrEngine | None = None,
    ) -> TestClient:
        # Deterministic OCR by default; real-Tesseract tests pass TesseractOcr explicitly.
        app = create_app(
            settings or make_settings(),
            handler=handler,
            limiter=limiter,
            configure_logs=False,
            model_adapter=model_adapter,
            ocr_engine=ocr_engine or FakeOcr(),
        )
        if configure_app is not None:
            configure_app(app)
        client = TestClient(app, raise_server_exceptions=raise_server_exceptions)
        client.__enter__()
        opened.append(client)
        return client

    yield _make
    for client in opened:
        # A test may already have closed a client (restart test); closing twice is harmless.
        with contextlib.suppress(Exception):
            client.__exit__(None, None, None)


@pytest.fixture
def client(client_factory: ClientFactory) -> TestClient:
    return client_factory()


@pytest.fixture
def db_session(settings: Settings) -> Iterator[Session]:
    engine = make_engine(settings.database_url)
    session = make_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def wait_for(predicate: Callable[[], bool], timeout: float = 10.0, interval: float = 0.02) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(interval)
    raise AssertionError("condition not met before timeout")


def create_shipment(client: TestClient, name: str = "Test shipment") -> str:
    response = client.post("/api/v1/shipments", json={"name": name})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def upload(
    client: TestClient,
    shipment_id: str,
    content: bytes,
    filename: str = "doc.pdf",
    content_type: str = "application/pdf",
) -> Any:
    return client.post(
        f"/api/v1/shipments/{shipment_id}/documents",
        files={"file": (filename, content, content_type)},
    )


def assert_error_shape(response: Any, status: int | None = None, code: str | None = None) -> None:
    if status is not None:
        assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}, body
    assert set(body["error"]) == {"code", "message", "request_id"}, body
    assert isinstance(body["error"]["code"], str) and body["error"]["code"]
    assert isinstance(body["error"]["message"], str)
    if code is not None:
        assert body["error"]["code"] == code, body
