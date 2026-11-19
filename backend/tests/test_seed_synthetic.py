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


@pytest.mark.slow
def test_review_fixtures_use_the_real_services(tmp_path: Path) -> None:
    """A proposal shown separately, source changes, and a removed approval, all made by the
    app's services from recorded values (skipped where the recorded run is absent)."""
    import sqlite3

    seed = _script()
    if not (seed.DEFAULT_SOURCE / "eval.db").is_file():
        pytest.skip("the recorded dev-pass run is not in this checkout")
    result = seed.seed(tmp_path / "s", seed.DEFAULT_SOURCE, ["dev-01", "dev-02"])
    seed.review_fixtures(result["url"], result["chosen"])
    db = sqlite3.connect(tmp_path / "s" / "cargomind.db")
    proposal = db.execute(
        "select p.raw_value, f.human_value from extracted_fields p "
        "join extracted_fields f on f.id = p.proposal_for_id where p.kind = 'proposal'"
    ).fetchall()
    assert proposal == [("6,588.8", "6,588.8 kg")]
    changed = db.execute("select count(*) from exceptions where source_changed = 1").fetchone()
    assert changed[0] >= 1
    events = [
        r[0]
        for r in db.execute(
            "select event_type from audit_events where event_type like 'shipment_appro%' "
            "order by created_at"
        )
    ]
    assert events == ["shipment_approved", "shipment_approval_invalidated"]
    statuses = dict(db.execute("select name, status from shipments").fetchall())
    assert statuses["dev-01"] == "open"
