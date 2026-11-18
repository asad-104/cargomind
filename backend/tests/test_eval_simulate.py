"""CI-width simulation (dev structure only in tests)."""

from __future__ import annotations

import pytest

from eval import simulate

pytestmark = pytest.mark.unit


def test_structure_counts_match_dev_truth() -> None:
    struct = simulate.structure("dev")
    assert len(struct) == 20
    assert sum(k for k, _ in struct) == 63  # dev ground-truth keys (truth-v2; 70 under truth-v1)


def test_simulation_is_seeded_and_narrows_with_better_arms() -> None:
    one = simulate.run(simulations=5, resamples=200, split="dev")
    two = simulate.run(simulations=5, resamples=200, split="dev")
    assert one == two
    widths = {(r["miss"], r["fp"]): r["half_width_mean"] for r in one["single_arm"]}
    assert widths[(0.05, 0.002)] < widths[(0.30, 0.02)]
