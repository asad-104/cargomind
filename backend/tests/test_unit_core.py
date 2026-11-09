"""Unit tests: config, logging/redaction, magic bytes, storage paths, filenames, layering."""

from __future__ import annotations

import ast
import io
import json
import logging
import secrets
from pathlib import Path

import pytest
from pydantic import ValidationError

from cargomind.adapters.storage.local import LocalStorage, StorageError
from cargomind.adapters.uploads.images import inspect_image
from cargomind.adapters.uploads.sniff import detect_file_type
from cargomind.config import Settings
from cargomind.db.enums import DetectedFileType
from cargomind.logging_config import (
    REDACTED,
    configure_logging,
    job_id_var,
    log_event,
    request_id_var,
)
from cargomind.services.ingestion import sanitize_filename
from tests.helpers.files import make_jpeg, make_pdf, make_png

pytestmark = pytest.mark.unit
SRC = Path(__file__).resolve().parents[1] / "src" / "cargomind"


# --- Config ---


def test_cors_wildcard_rejected_at_startup() -> None:  # AC-65
    with pytest.raises(ValidationError, match="not allowed"):
        Settings(_env_file=None, cors_allowed_origins=["*"])


def test_cors_origins_parsed_from_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "http://localhost:5173, http://127.0.0.1:5173")
    settings = Settings(_env_file=None)
    assert settings.cors_allowed_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_latest_model_alias_rejected() -> None:
    with pytest.raises(ValidationError, match="pinned"):
        Settings(_env_file=None, model_name="mistral-small-latest")


def test_api_key_optional_and_hidden_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    assert Settings(_env_file=None).mistral_api_key is None
    canary = "canary-" + secrets.token_hex(12)
    settings = Settings(_env_file=None, mistral_api_key=canary)
    assert canary not in repr(settings)
    assert canary not in str(settings.model_dump())
    assert settings.secret_values() == [canary]


# --- Logging ---


def _capture(secrets: list[str] | None = None) -> tuple[io.StringIO, logging.Handler]:
    buf = io.StringIO()
    handler = configure_logging("DEBUG", secrets or [], stream=buf)
    return buf, handler


def test_json_lines_carry_request_and_job_ids() -> None:  # AC-58
    buf, handler = _capture()
    try:
        logger = logging.getLogger("cargomind.test")
        t1 = request_id_var.set("req-abc12345")
        log_event(logger, "api_line", path="/x")
        request_id_var.reset(t1)
        t2 = job_id_var.set("job-xyz")
        log_event(logger, "worker_line")
        job_id_var.reset(t2)
        lines = [json.loads(line) for line in buf.getvalue().splitlines()]
        assert lines[0]["request_id"] == "req-abc12345" and lines[0]["event"] == "api_line"
        assert lines[1]["job_id"] == "job-xyz" and "request_id" not in lines[1]
    finally:
        logging.getLogger().removeHandler(handler)


def test_redaction_filter_removes_secret_everywhere() -> None:  # AC-61
    secret = "canary-" + secrets.token_hex(12)
    buf, handler = _capture([secret])
    try:
        logger = logging.getLogger("cargomind.test")
        logger.info("message with %s inside", secret)
        log_event(logger, "fields", detail=f"x{secret}x", nested={"k": [secret]})
        try:
            raise RuntimeError(f"failure mentions {secret}")
        except RuntimeError:
            logger.exception("with traceback")
        output = buf.getvalue()
        assert secret not in output
        assert output.count(REDACTED) >= 4
    finally:
        logging.getLogger().removeHandler(handler)


# --- Magic bytes ---


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (make_pdf(1), DetectedFileType.pdf),
        (make_png(), DetectedFileType.png),
        (make_jpeg(), DetectedFileType.jpeg),
        (b"GIF89a....", None),
        (b"PK\x03\x04zipfile", None),
        (b"<html><script>", None),
        (b"", None),
    ],
)
def test_detect_file_type_from_bytes_only(
    content: bytes, expected: DetectedFileType | None
) -> None:
    assert detect_file_type(content[:16]) == expected


# --- Images (AC-05) ---


def test_image_pixel_limit_checked_before_decode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PIL import ImageFile

    path = tmp_path / "big.png"
    path.write_bytes(make_png(1200, 1000, mode="1"))

    def no_decode(self: object) -> None:
        raise AssertionError("pixel data must not be decoded")

    monkeypatch.setattr(ImageFile.ImageFile, "load", no_decode)
    result = inspect_image(path, max_pixels=1_000_000)
    assert not result.ok and result.reason == "too_many_pixels"


def test_image_within_limit_accepted(tmp_path: Path) -> None:
    path = tmp_path / "ok.jpg"
    path.write_bytes(make_jpeg(100, 50))
    assert inspect_image(path, max_pixels=1_000_000).ok


# --- Storage and filenames (AC-07) ---


@pytest.mark.parametrize(
    "stored_name",
    ["../escape.pdf", "a/b.pdf", "x.pdf", "0" * 32 + ".exe", "/etc/passwd", "0" * 32 + ".pdf/.."],
)
def test_storage_rejects_names_not_generated_by_server(tmp_path: Path, stored_name: str) -> None:
    storage = LocalStorage(tmp_path / "uploads", tmp_path / "tmp")
    with pytest.raises(StorageError):
        storage.path_for(stored_name)


def test_storage_commit_uses_uuid_name_inside_root(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path / "uploads", tmp_path / "tmp")
    temp, fh = storage.open_temp()
    fh.write(b"%PDF-1.7")
    fh.close()
    name = storage.commit(temp, "pdf")
    path = storage.path_for(name)
    assert path.parent == (tmp_path / "uploads").resolve()
    assert oct(path.stat().st_mode & 0o777) == "0o600"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd", "passwd"),
        ("..\\..\\windows\\system32\\x.pdf", "x.pdf"),
        ("evil\x00name.pdf", "evilname.pdf"),
        ("line\nbreak.pdf", "linebreak.pdf"),
        ("", "upload"),
        ("....", "upload"),
        ("/", "upload"),
    ],
)
def test_sanitize_filename(raw: str, expected: str) -> None:
    assert sanitize_filename(raw) == expected


# --- Layering (AC-31 and ADR 0002) ---

FORBIDDEN_FOR_PIPELINE = (
    "cargomind.adapters",
    "cargomind.db",
    "cargomind.api",
    "cargomind.services",
    "cargomind.worker",
    "sqlalchemy",
    "httpx",
    "fastapi",
    "starlette",
    "requests",
    "socket",
    "subprocess",
    "urllib",
    "http",
    "sqlite3",
    "shutil",
    "pathlib",
    "os",
)
FORBIDDEN_FOR_API = ("cargomind.db.models", "cargomind.db.session", "cargomind.adapters")


def _imports(package_dir: Path) -> list[tuple[Path, str]]:
    found: list[tuple[Path, str]] = []
    for path in package_dir.rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.extend((path, alias.name) for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.append((path, node.module))
    return found


@pytest.mark.parametrize(
    ("package", "forbidden"), [("pipeline", FORBIDDEN_FOR_PIPELINE), ("api", FORBIDDEN_FOR_API)]
)
def test_layer_imports(package: str, forbidden: tuple[str, ...]) -> None:
    bad = [
        (str(p.relative_to(SRC)), mod)
        for p, mod in _imports(SRC / package)
        if any(mod == f or mod.startswith(f + ".") for f in forbidden)
    ]
    assert bad == []
