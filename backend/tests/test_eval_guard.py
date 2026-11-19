"""Held-out lock: evaluation code refuses held-out paths without the full manifest hash.
These tests never open a held-out file."""

from __future__ import annotations

from pathlib import Path

import pytest

from eval import arms, guard, oracle, runner, simulate
from eval.workspace import offline_settings

pytestmark = pytest.mark.unit
HELD = guard.DATASETS / "heldout"


def test_dev_paths_need_no_unlock() -> None:
    guard.require_unlock([guard.DATASETS / "dev" / "dev-01"], None)


@pytest.mark.parametrize(
    "unlock", [None, "", "0" * 64, "9ca07a78", "heldout", "--heldout-manifest-sha256"]
)
def test_heldout_refused_without_full_manifest_hash(unlock: str | None) -> None:
    with pytest.raises(guard.HeldoutLockedError):
        guard.require_unlock([HELD / "ho-01"], unlock)


def test_heldout_path_tricks_are_caught() -> None:
    sneaky = guard.DATASETS / "dev" / ".." / "heldout" / "ho-02"
    with pytest.raises(guard.HeldoutLockedError):
        guard.require_unlock([sneaky], None)
    with pytest.raises(guard.HeldoutLockedError):
        guard.require_unlock([HELD], None)


def test_full_hash_unlocks_the_guard_only() -> None:
    guard.require_unlock([HELD / "ho-01"], guard.manifest_hash())  # no file is opened


def test_runner_arms_refuse_heldout(tmp_path: Path) -> None:
    with pytest.raises(guard.HeldoutLockedError):
        arms.ArmContext(tmp_path, "heldout", [HELD / "ho-01"], offline_settings(tmp_path))


def test_estimate_oracle_and_simulation_refuse_heldout(tmp_path: Path) -> None:
    with pytest.raises(guard.HeldoutLockedError):
        runner.estimate_split("heldout", offline_settings(tmp_path), None)  # type: ignore[arg-type]
    with pytest.raises(guard.HeldoutLockedError):
        oracle.run("heldout")
    with pytest.raises(guard.HeldoutLockedError):
        simulate.structure("heldout")


def test_cli_flag_name() -> None:
    assert guard.FLAG == "--heldout-manifest-sha256"


def test_bundle_folders_skip_hidden_entries(tmp_path: Path) -> None:
    (tmp_path / "dev-02").mkdir()
    (tmp_path / "dev-01").mkdir()
    (tmp_path / ".DS_Store").write_bytes(b"\x00")
    (tmp_path / ".hidden-dir").mkdir()
    assert [p.name for p in guard.bundle_folders(tmp_path)] == ["dev-01", "dev-02"]


def test_eval_lists_bundle_folders_only_through_the_guard() -> None:
    # Every split listing goes through guard.bundle_folders, so a hidden file in a split
    # directory never reaches truth loading.
    eval_dir = Path(guard.__file__).parent
    for module in ("oracle", "report", "runner", "simulate"):
        assert ".iterdir()" not in (eval_dir / f"{module}.py").read_text(), module
