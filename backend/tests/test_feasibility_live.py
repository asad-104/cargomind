"""Live feasibility test wrapper (Phase 3c). Marked `integration`: deselected by `make check`,
`make test-all` and CI. Runs the real Gemini API only with CARGOMIND_LIVE_FEASIBILITY=1 and
an approved estimate (CLAUDE.md rule 3). `--plan` (no API call) is the default here."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration
REPO = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(
    os.environ.get("CARGOMIND_LIVE_FEASIBILITY") != "1",
    reason="live Gemini calls need CARGOMIND_LIVE_FEASIBILITY=1 and approval",
)
def test_feasibility_plan_within_caps() -> None:
    env = {**os.environ, "PYTHONPATH": f"{REPO / 'backend' / 'src'}:{REPO / 'backend'}"}
    done = subprocess.run(
        [sys.executable, "eval/feasibility.py", "--plan"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-2000:]
    assert "Plan within caps: yes" in done.stdout
