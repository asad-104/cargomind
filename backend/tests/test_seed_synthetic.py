"""The synthetic-example seed script refuses anything but DEV bundles and scratch targets."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.unit
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_synthetic_examples.py"


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_synthetic_examples", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("bundle", ["heldout-01", "dev-99", "../heldout/x", "dev-1"])
def test_refuses_non_dev_bundles(tmp_path: Path, bundle: str) -> None:
    with pytest.raises(SystemExit, match="not a DEV bundle"):
        _script().seed(tmp_path / "out", tmp_path, [bundle])


def test_refuses_the_app_data_directory() -> None:
    seed = _script()
    with pytest.raises(SystemExit, match="app's data directory"):
        seed.seed(seed.APP_DATA / "scratch", seed.DEFAULT_SOURCE, ["dev-02"])


def test_refuses_a_non_empty_target(tmp_path: Path) -> None:
    (tmp_path / "existing.db").write_text("x")
    with pytest.raises(SystemExit, match="not empty"):
        _script().seed(tmp_path, tmp_path, ["dev-02"])
