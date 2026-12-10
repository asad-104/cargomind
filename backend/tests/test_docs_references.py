"""Every test a document cites exists (failure-modes, threat-model, ac-coverage, data-card).

Citations use `file.py::test_name`; a bare `::test_name` refers to the last file named
before it. Files are looked up under backend/tests, eval and frontend; frontend tests are
cited by file only (`frontend/tests/visual/a11y.spec.ts`) and must exist.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "backend" / "tests"
DOCS = [
    "docs/failure-modes.md",
    "docs/threat-model.md",
    "docs/ac-coverage.md",
    "docs/data-card.md",
]
TOKEN = re.compile(r"`?([\w./-]+\.py)?::(test_\w+)|(frontend/[\w./-]+\.(?:tsx|ts|mjs))")


def _functions(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    return {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)}


def _resolve(name: str) -> Path | None:
    for base in (TESTS, ROOT, ROOT / "backend"):
        candidate = base / name
        if candidate.is_file():
            return candidate
    return None


@pytest.mark.parametrize("doc", DOCS)
def test_cited_tests_exist(doc: str) -> None:
    path = ROOT / doc
    if not path.exists():
        pytest.skip(f"{doc} not written yet")
    missing: list[str] = []
    current: Path | None = None
    cited = 0
    for match in TOKEN.finditer(path.read_text()):
        file_name, test_name, frontend = match.groups()
        if frontend:
            cited += 1
            if not (ROOT / frontend).is_file():
                missing.append(frontend)
            continue
        if file_name:
            current = _resolve(file_name)
            if current is None:
                missing.append(file_name)
                continue
        if current is None:
            missing.append(f"::{test_name} (no file before it)")
            continue
        cited += 1
        if test_name not in _functions(current):
            missing.append(f"{current.name}::{test_name}")
    assert cited > 0, f"{doc} cites no tests"
    assert not missing, f"{doc} cites tests that do not exist: {missing}"


def test_threat_model_states_the_corpus_size() -> None:
    """The hostile-upload corpus size quoted in the threat model is the real one.

    Commit 896176b's message said 50; the corpus has always had 49 cases.
    """
    from tests.helpers.hostile import corpus

    size = len(corpus())
    text = (ROOT / "docs" / "threat-model.md").read_text()
    stated = {int(n) for n in re.findall(r"\b(\d+) cases\b", text)}
    assert stated == {size}, f"threat model states {stated}, corpus has {size}"
