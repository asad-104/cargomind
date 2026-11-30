"""Pre-registration freeze, as a historical record (pre-registration §12, §15, §16, §18).

The held-out run was done and scored once on 2026-11-30 (docs/evaluation/run-log.md). Since
then the frozen files are protected as they are in the tagged freeze commits, not in the
working tree:
- Each freeze tag still points at its recorded commit, and every file in that commit's §18
  table hashes as recorded there. The pre-registration's own hash covers its bytes before
  the FREEZE marker line. Later changes to those paths are ordinary work and do not alter
  the evaluation; re-scoring the held-out run uses the files from the tag.
- The working tree's §12 deviation log still begins with the rows recorded at the tag
  (append-only).
- The evaluation pins every prediction-affecting setting, whatever the environment says.
- A live run refuses a primary model other than the frozen one.
- The scorer reads held-out only with the unlock. No held-out file is opened here.

Needs the git history and tags (a full clone; CI checks out with fetch-depth 0).
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from cargomind.config import Settings
from eval import arms, guard, report

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
PREREG = "docs/evaluation/preregistration.md"
MARKER = (
    "<!-- FREEZE: the SHA-256 of this document is computed over the bytes before this line. -->"
)
ROW = re.compile(r"^\| `([^`]+)` \| [^|]+ \| `([0-9a-f]{64})` \|$")

#: The freeze tags, the commits they must point at, and the pre-registration's own hash at
#: each (v1: before any deviation; v1.1: after deviation 1, the version the held-out run used).
TAGS = {
    "prereg-freeze-v1": (
        "b36ef4de57dd8ffbc9a6eb413b1898dade094b03",
        "ab6b9eabaf458f44b19f7c1c5e4e6d7640418c8550d6ed9b4e1791d1424b0531",
    ),
    "prereg-freeze-v1.1": (
        "23955fb3b1fe52034a8f16925af1a9a5150bbbf3",
        "21d152de2c0c3647f88e4abfe44bd42697e9d20032e22d58dea9f7be3e538f66",
    ),
}
#: The tag in force for the held-out run.
IN_FORCE = "prereg-freeze-v1.1"
#: Deviation-log rows at the tag in force (deviation 1).
DEVIATIONS_AT_TAG = 1


def _git(*args: str) -> bytes:
    try:
        return subprocess.run(
            ["git", "-C", str(ROOT), *args], capture_output=True, check=True
        ).stdout
    except subprocess.CalledProcessError as exc:  # pragma: no cover - message only
        pytest.fail(
            f"git {' '.join(args)} failed: the freeze check needs the full history and the "
            f"freeze tags ({exc.stderr.decode(errors='replace').strip()})"
        )


def at(commit: str, path: str) -> bytes:
    """A file's bytes in a commit."""
    return _git("show", f"{commit}:{path}")


def file_hash(path: str, data: bytes) -> str:
    if path == PREREG:
        data = data[: data.index(MARKER.encode())]
    return hashlib.sha256(data).hexdigest()


def frozen_table(text: str) -> dict[str, str]:
    assert text.count(MARKER) == 1
    rows = [ROW.match(line) for line in text.split(MARKER, 1)[1].splitlines()]
    return {m.group(1): m.group(2) for m in rows if m}


def deviation_rows(text: str) -> list[str]:
    """Rows of the §12 deviation-log table, excluding the header and separator."""
    section = text.split("## 12. Deviation log", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| ")]
    return [r for r in rows[1:] if not r.startswith("|---")]


@pytest.mark.parametrize("tag", sorted(TAGS))
def test_each_freeze_tag_points_at_its_recorded_commit(tag: str) -> None:
    commit, _ = TAGS[tag]
    assert _git("rev-parse", f"{tag}^{{commit}}").decode().strip() == commit


@pytest.mark.parametrize("tag", sorted(TAGS))
def test_every_file_in_the_tagged_commit_hashes_as_recorded(tag: str) -> None:
    commit, prereg_hash = TAGS[tag]
    table = frozen_table(at(commit, PREREG).decode())
    assert len(table) >= 30
    assert table[PREREG] == prereg_hash
    changed = {p for p, h in table.items() if file_hash(p, at(commit, p)) != h}
    assert not changed, f"files in {tag} do not hash as its §18 records: {sorted(changed)}"


def test_the_deviation_log_is_append_only_since_the_tag_in_force() -> None:
    commit, _ = TAGS[IN_FORCE]
    tagged = deviation_rows(at(commit, PREREG).decode())
    assert len(tagged) == DEVIATIONS_AT_TAG, tagged
    assert all(re.match(r"^\| 20\d\d-\d\d-\d\d", r) for r in tagged), tagged
    assert IN_FORCE in tagged[0]
    current = deviation_rows((ROOT / PREREG).read_text())
    assert current[: len(tagged)] == tagged, "a deviation row recorded at the tag was changed"
    v1_commit, v1_hash = TAGS["prereg-freeze-v1"]
    assert file_hash(PREREG, at(v1_commit, PREREG)) == v1_hash
    # At v1 the log held only a "none as of the freeze" placeholder: no dated row.
    v1_rows = deviation_rows(at(v1_commit, PREREG).decode())
    assert not any(re.match(r"^\| 20\d\d-", r) for r in v1_rows), v1_rows


def test_the_frozen_table_covers_prompts_schemas_baseline_maps_and_scorer() -> None:
    table = frozen_table(at(TAGS[IN_FORCE][0], PREREG).decode())
    for required in (
        "backend/src/cargomind/pipeline/prompts/extraction_v2.py",
        "backend/src/cargomind/pipeline/prompts/extraction_image_v2.py",
        "eval/prompts.py",
        "backend/src/cargomind/pipeline/schemas.py",
        "backend/src/cargomind/pipeline/reconciliation.py",
        "backend/src/cargomind/pipeline/validation.py",
        "backend/src/cargomind/pipeline/normalization.py",
        "eval/baseline.py",
        "eval/keys.py",
        "eval/oracle.py",
        "eval/metrics.py",
        "eval/stats.py",
        "eval/report.py",
        "eval/arms.py",
        "eval/datasets/manifest.json",
    ):
        assert required in table, required


def test_evaluation_pins_frozen_settings_whatever_the_environment(tmp_path: Path) -> None:
    env = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path}/e.db",
        model_temperature=0.7,
        gemini_primary_thinking="HIGH",
        budget_attempts_per_page=1,
        page_image_route="tesseract",
        render_dpi=300,
        validation_line_tolerance=Decimal("1"),
        reconciliation_weight_relative_tolerance=Decimal("0.5"),
    )
    pinned = arms.pin_generation(env)
    for name, value in arms.EVAL_FROZEN_SETTINGS.items():
        assert getattr(pinned, name) == value, name
    assert pinned.model_max_output_tokens == 8192
    assert arms.EVAL_MAX_OUTPUT_TOKENS_WHOLE_DOCUMENT == 16384


def test_frozen_settings_equal_the_app_defaults() -> None:
    for name, value in arms.EVAL_FROZEN_SETTINGS.items():
        assert Settings.model_fields[name].default == value, name


def test_live_run_refuses_a_model_other_than_the_frozen_one(tmp_path: Path) -> None:
    frozen = arms.FROZEN_PRIMARY_MODEL
    ok = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path}/e.db",
        gemini_primary_model=frozen["id"],
        gemini_primary_verified_version=frozen["verified_version"],
        gemini_primary_listed_version=frozen["listed_version"],
    )
    arms.check_frozen_model(ok)
    for field, value in (
        ("gemini_primary_listed_version", "3.5-flash-lite-09-2026"),
        ("gemini_primary_model", "gemini-3.1-flash-lite"),
        ("gemini_primary_verified_version", ""),
    ):
        with pytest.raises(arms.FrozenModelMismatchError):
            arms.check_frozen_model(ok.model_copy(update={field: value}))


def test_scorer_reads_heldout_only_with_the_unlock(tmp_path: Path) -> None:
    with pytest.raises(guard.HeldoutLockedError):
        report.build(tmp_path, Settings(data_dir=tmp_path), split="heldout")
