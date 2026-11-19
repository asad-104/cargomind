"""Pre-registration freeze (prereg-freeze-v1, pre-registration §15, §16, §18).

- Every frozen file's SHA-256 equals the table in pre-registration §18. The
  pre-registration's own hash covers its bytes before the FREEZE marker line. A change to a
  frozen file fails this test until the table is updated, and updating it requires a
  deviation-log entry (§12, CLAUDE.md).
- The evaluation pins every prediction-affecting setting, whatever the environment says.
- A live run refuses a primary model other than the frozen one.
- The scorer reads held-out only with the unlock. No held-out file is opened here.
"""

from __future__ import annotations

import hashlib
import re
from decimal import Decimal
from pathlib import Path

import pytest

from cargomind.config import Settings
from eval import arms, guard, report

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
PREREG = ROOT / "docs" / "evaluation" / "preregistration.md"
MARKER = (
    "<!-- FREEZE: the SHA-256 of this document is computed over the bytes before this line. -->"
)
ROW = re.compile(r"^\| `([^`]+)` \| [^|]+ \| `([0-9a-f]{64})` \|$")


def file_hash(path: Path) -> str:
    data = path.read_bytes()
    if path == PREREG:
        data = data[: data.index(MARKER.encode())]
    return hashlib.sha256(data).hexdigest()


def frozen_table() -> dict[str, str]:
    text = PREREG.read_text()
    assert text.count(MARKER) == 1
    rows = [ROW.match(line) for line in text.split(MARKER, 1)[1].splitlines()]
    return {m.group(1): m.group(2) for m in rows if m}


def test_every_frozen_file_matches_its_recorded_hash() -> None:
    table = frozen_table()
    assert len(table) >= 30
    assert "docs/evaluation/preregistration.md" in table
    changed = {p for p, h in table.items() if file_hash(ROOT / p) != h}
    assert not changed, (
        f"frozen files changed after prereg-freeze-v1: {sorted(changed)}; "
        "log a deviation in pre-registration §12 before updating §18"
    )


#: The pre-registration's hash at tag prereg-freeze-v1 (before any deviation).
V1_PREREG_SHA256 = "ab6b9eabaf458f44b19f7c1c5e4e6d7640418c8550d6ed9b4e1791d1424b0531"
#: Number of deviation-log rows at the current amendment (prereg-freeze-v1.1: one).
DEVIATIONS_RECORDED = 1


def deviation_rows() -> list[str]:
    """Rows of the §12 deviation-log table, excluding the header and separator."""
    text = PREREG.read_text()
    section = text.split("## 12. Deviation log", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| ")]
    return [r for r in rows[1:] if not r.startswith("|---")]


def test_every_change_since_v1_has_a_deviation_entry() -> None:
    # The pre-registration differs from its v1 bytes only through logged deviations, and
    # each amendment updates this count together with §12 and §18.
    rows = deviation_rows()
    assert file_hash(PREREG) != V1_PREREG_SHA256
    assert len(rows) == DEVIATIONS_RECORDED, rows
    assert all(re.match(r"^\| 20\d\d-\d\d-\d\d", r) for r in rows), rows
    assert "prereg-freeze-v1.1" in rows[0]


def test_the_frozen_table_covers_prompts_schemas_baseline_maps_and_scorer() -> None:
    table = frozen_table()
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
