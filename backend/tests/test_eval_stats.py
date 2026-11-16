"""Evaluation statistics (pre-registration §9)."""

from __future__ import annotations

import pytest

from eval import stats

pytestmark = pytest.mark.unit


def test_pooled_f1_is_micro() -> None:
    assert stats.pooled_f1([(1, 0, 0), (0, 1, 1)]) == pytest.approx(2 / 4)
    assert stats.pooled_f1([(0, 0, 0)]) == 1.0  # nothing to find, nothing predicted


def test_wilson_known_values() -> None:
    lo, hi = stats.wilson(8, 10)
    assert (round(lo, 4), round(hi, 4)) == (0.4902, 0.9433)
    assert stats.wilson(0, 0) == (0.0, 1.0)


def test_quantile_linear() -> None:
    assert stats.quantile([0.0, 1.0, 2.0, 3.0], 0.5) == 1.5


def test_paired_bootstrap_is_seeded_and_paired() -> None:
    bundles = [f"b{i}" for i in range(30)]
    a = {b: (3, 1 if i % 3 == 0 else 0, 0) for i, b in enumerate(bundles)}
    worse = {b: (2, 1, 1) for b in bundles}
    one = stats.paired_bootstrap({"A": a, "B": worse}, bundles, [("A", "B")], resamples=500, seed=7)
    two = stats.paired_bootstrap({"A": a, "B": worse}, bundles, [("A", "B")], resamples=500, seed=7)
    assert one == two
    assert one["A - B"].low > 0
    same = stats.paired_bootstrap({"A": a, "B": dict(a)}, bundles, [("A", "B")], resamples=200)
    assert (same["A - B"].low, same["A - B"].high) == (0.0, 0.0)  # paired draws
