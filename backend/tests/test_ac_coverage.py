"""Every acceptance criterion has a test or a documented gap (docs/ac-coverage.md)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ac_coverage.py"


@pytest.fixture(scope="module")
def coverage() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ac_coverage", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ac_coverage"] = module
    spec.loader.exec_module(module)
    return module


def test_ranges_and_single_references_are_parsed(coverage: ModuleType) -> None:
    assert coverage.refs("spec AC-01 to AC-04, AC-42") == {1, 2, 3, 4, 42}
    assert coverage.refs("# AC-68") == {68}


def test_every_ac_is_tested_or_a_documented_gap(coverage: ModuleType) -> None:
    acs = coverage.spec_acs()
    assert len(acs) == 100 and min(acs) == 1 and max(acs) == 100
    tests, files = coverage.collect()
    untested = [ac for ac in acs if not (tests.get(ac) or files.get(ac))]
    assert sorted(untested) == sorted(coverage.GAPS), untested


def test_committed_matrix_is_current(coverage: ModuleType) -> None:
    acs = coverage.spec_acs()
    tests, files = coverage.collect()
    assert coverage.REPORT.read_text() == coverage.render(acs, tests, files), (
        "run `make ac-coverage`"
    )
