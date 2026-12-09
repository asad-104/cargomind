"""Licence policy check (CLAUDE.md rule 11; docs/licences.md; `make licences-check`)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "licence_report.py"


@pytest.fixture(scope="module")
def report() -> ModuleType:
    spec = importlib.util.spec_from_file_location("licence_report", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["licence_report"] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "licence",
    [
        "MIT",
        "Apache-2.0",
        "BSD-3-Clause",
        "ISC",
        "MPL-2.0",
        "(MPL-2.0 OR Apache-2.0)",
        "Apache-2.0 OR BSD-2-Clause",
        "BSD-3-Clause AND Apache-2.0",
        "LGPL-3.0-or-later",
        "MIT OR GPL-3.0-only",
    ],
)
def test_allowed_licences_pass(report: ModuleType, licence: str) -> None:
    assert report.verdict(licence) is None


@pytest.mark.parametrize(
    ("licence", "reason"),
    [
        ("AGPL-3.0-only", "forbidden"),
        ("AGPL-3.0-or-later", "forbidden"),
        ("GPL-3.0-or-later", "forbidden"),
        ("GPL-2.0-only", "forbidden"),
        ("SSPL-1.0", "forbidden"),
        ("EPL-2.0 OR GPL-3.0-or-later", "forbidden"),
        ("UNKNOWN", "unknown"),
        ("EPL-2.0", "not allowed"),
        ("MIT AND CC-BY-NC-4.0", "not allowed"),
        ("Commercial", "not allowed"),
    ],
)
def test_forbidden_or_unknown_licences_fail(report: ModuleType, licence: str, reason: str) -> None:
    result = report.verdict(licence)
    assert result is not None and reason in result


def test_free_text_metadata_is_normalised(report: ModuleType) -> None:
    assert report.normalise("Apache Software License") == "Apache-2.0"
    assert report.normalise("MIT License") == "MIT"
    assert report.normalise("PSFL") == "PSF-2.0"


def test_committed_report_is_current_and_clean(report: ModuleType) -> None:
    """The committed docs/licences.md matches the lockfiles, and nothing violates the policy."""
    deps = report.python_deps() + report.js_deps()
    assert [d for d in deps if report.verdict(d.licence)] == []
    assert report.REPORT.read_text() == report.render(deps), "run `make licences`"
    names = {d.name for d in deps}
    assert {"fastapi", "pypdf", "react", "@axe-core/playwright"} <= names
