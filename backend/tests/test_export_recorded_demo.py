"""Recorded-demo export determinism (backend/scripts/export_recorded_demo.py, ADR 0042).

Re-exporting unchanged inputs must give byte-identical files: label events take their ID
and time from the source run, and the API is snapshotted on a fixed clock (the latest
recorded event). The export needs a recorded run (eval/runs, git-ignored); without one the
export test skips with that reason. The clock and label rules are tested without it.
"""

from __future__ import annotations

import filecmp
import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "backend" / "scripts" / "export_recorded_demo.py"
RUN = REPO / "eval" / "runs" / "dev-pass-3"


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("export_recorded_demo", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tree(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


@pytest.mark.unit
def test_the_clock_is_fixed_only_while_snapshotting() -> None:
    script = _script()
    from cargomind.services import export, reads

    as_of = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    with script._clock(as_of):
        for module in (export, reads):
            assert getattr(module, "datetime").now(UTC) == as_of  # noqa: B009
    for module in (export, reads):
        assert getattr(module, "datetime") is datetime  # noqa: B009


@pytest.mark.slow
@pytest.mark.skipif(not (RUN / "A" / "eval.db").is_file(), reason="no recorded run on this machine")
def test_reexporting_unchanged_inputs_is_byte_identical(tmp_path: Path) -> None:
    script = _script()
    sources = (("dev-pass-3", ("dev-02",)),)
    first, second = tmp_path / "one", tmp_path / "two"
    m1 = script.export(first, sources)
    m2 = script.export(second, sources)
    assert m1 == m2
    assert _tree(first) == _tree(second)
    same, different, errors = filecmp.cmpfiles(first, second, _tree(first), shallow=False)
    assert (different, errors) == ([], [])
    assert len(same) == len(_tree(first)) > 50
    manifest = json.loads((first / "public" / "recorded" / "manifest.json").read_text())
    # Provenance without the clock: the snapshot's time is a recorded event's time.
    assert "generated_at" not in manifest and "repo_commit" not in manifest
    assert manifest["as_of"].startswith("2026-11")
    assert manifest["generator_sha256"] == script._sha(SCRIPT.read_bytes())
