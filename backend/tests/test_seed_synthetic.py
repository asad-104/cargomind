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
    result = seed.seed(tmp_path / "s", seed.DEFAULT_SOURCE, ["dev-01", "dev-08"])
    seed.review_fixtures(result["url"], result["chosen"])
    db = sqlite3.connect(tmp_path / "s" / "cargomind.db")
    proposal = db.execute(
        "select p.raw_value, f.human_value from extracted_fields p "
        "join extracted_fields f on f.id = p.proposal_for_id where p.kind = 'proposal'"
    ).fetchall()
    assert proposal == [("Ningbo", "Port Antwerp, Belgium")]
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


@pytest.mark.slow
def test_failure_fixture_replays_recorded_answers_and_fails_one_page(tmp_path: Path) -> None:
    """dev-15 through the app's pipeline: every value equals dev pass 3's recorded value,
    exactly one page fails, it is labelled, and no model-call record is left behind."""
    import json
    import sqlite3

    seed = _script()
    if not (seed.DEFAULT_SOURCE / "eval.db").is_file():
        pytest.skip("the recorded dev-pass run is not in this checkout")
    seed.seed(tmp_path / "s", seed.DEFAULT_SOURCE, ["dev-02"])
    db = sqlite3.connect(tmp_path / "s" / "cargomind.db")
    src = sqlite3.connect(seed.DEFAULT_SOURCE / "eval.db")
    sid = db.execute("select id from shipments where name = ?", (seed.FAILURE_BUNDLE,)).fetchone()[
        0
    ]
    recorded_sid = json.loads(
        (seed.DEFAULT_SOURCE / "bundles" / f"{seed.FAILURE_BUNDLE}.json").read_text()
    )["shipment_id"]
    query = (
        "select d.original_filename, f.page_number, f.field_path, f.raw_value "
        "from extracted_fields f join documents d on d.id = f.document_id "
        "where d.shipment_id = ? and f.kind = 'extracted'"
    )
    got = set(db.execute(query, (sid,)).fetchall())
    name, page = seed.FAILURE_PAGE
    want = {r for r in src.execute(query, (recorded_sid,)) if (r[0], r[1]) != (name, page)}
    assert got == want
    failures = db.execute(
        "select title from exceptions where shipment_id = ? "
        "and source_type = 'page_extraction_failure'",
        (sid,),
    ).fetchall()
    assert failures == [(f"Extraction failed on page {page}",)]
    labels = {
        r[0]
        for r in db.execute("select event_type from audit_events where shipment_id = ?", (sid,))
    }
    assert {"synthetic_example_seeded", "fixture_simulated_failure"} <= labels
    assert db.execute("select count(*) from model_calls").fetchone() == (0,)
    assert db.execute("select count(*) from response_cache").fetchone() == (0,)
    users = db.execute(
        "select count(*) from audit_events where shipment_id = ? and actor = 'user'", (sid,)
    ).fetchone()
    assert users == (0,)
