"""Security defaults the threat model relies on (docs/threat-model.md, TB1, TB6, TB7)."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient
from starlette.routing import Mount

from cargomind.config import Settings
from cargomind.main import create_app
from tests.conftest import ClientFactory, SettingsFactory

ROOT = Path(__file__).resolve().parents[2]


def test_api_binds_to_loopback_by_default() -> None:
    assert Settings(_env_file=None).api_host == "127.0.0.1"


def test_no_directory_is_served_statically(make_settings: SettingsFactory) -> None:
    """Uploaded files are reachable only through the document endpoints (AC-07)."""
    app = create_app(make_settings(), configure_logs=False)
    assert not [r for r in app.routes if isinstance(r, Mount)]


def test_api_docs_are_off_in_prod(
    client_factory: ClientFactory, make_settings: SettingsFactory
) -> None:
    client: TestClient = client_factory(make_settings(app_env="prod"))
    assert client.get("/api/docs").status_code == 404
    assert client.get("/openapi.json").status_code in {200, 404}  # schema only, no UI


def test_env_example_holds_names_only_and_env_files_are_ignored() -> None:
    example = (ROOT / ".env.example").read_text()
    for line in example.splitlines():
        if re.match(r"^\s*\w*(API_KEY|SECRET|PASSWORD)\s*=", line):
            assert line.split("=", 1)[1].strip() == "", "a key value in .env.example"
    ignored = (ROOT / ".gitignore").read_text().splitlines()
    assert ".env" in ignored and ".env.*" in ignored
    assert "!.env.example" in ignored  # the example (names only) is the one env file committed
