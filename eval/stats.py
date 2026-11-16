"""Statistics (pre-registration §9): pooled micro F1, Wilson intervals, and the paired
bootstrap resampled by bundle (10,000 resamples, recorded seed, 95% percentile interval).
Pure Python; no external dependency."""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

Counts = tuple[int, int, int]  # (TP, FP, FN)
BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_SEED = 20261117


def f1(tp: int, fp: int, fn: int) -> float:
    denom = 2 * tp + fp + fn
    return 1.0 if denom == 0 else 2 * tp / denom


def pooled_f1(counts: Iterable[Counts]) -> float:
    tp = fp = fn = 0
    for a, b, c in counts:
        tp, fp, fn = tp + a, fp + b, fn + c
    return f1(tp, fp, fn)


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Wilson score interval for k successes in n trials (95% by default)."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def quantile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile of sorted values (as numpy's default)."""
    if not sorted_values:
        return math.nan
    pos = (len(sorted_values) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


@dataclass(frozen=True)
class Interval:
    point: float
    low: float
    high: float

    @property
    def half_width(self) -> float:
        return (self.high - self.low) / 2


def paired_bootstrap(
    per_arm: dict[str, dict[str, Counts]],
    bundles: Sequence[str],
    differences: Sequence[tuple[str, str]] = (),
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Interval]:
    """Every resample draws len(bundles) bundle IDs with replacement and recomputes pooled
    F1 for every arm on the same draw. Keys: arm names and "X - Y" for differences."""
    rng = random.Random(seed)  # noqa: S311 - statistical resampling, recorded seed
    samples: dict[str, list[float]] = {a: [] for a in per_arm}
    for x, y in differences:
        samples[f"{x} - {y}"] = []
    n = len(bundles)
    for _ in range(resamples):
        draw = [bundles[rng.randrange(n)] for _ in range(n)]
        scores = {a: pooled_f1(per_arm[a][b] for b in draw) for a in per_arm}
        for a, v in scores.items():
            samples[a].append(v)
        for x, y in differences:
            samples[f"{x} - {y}"].append(scores[x] - scores[y])
    out: dict[str, Interval] = {}
    for name, values in samples.items():
        values.sort()
        if " - " in name:
            x, y = name.split(" - ")
            point = pooled_f1(per_arm[x][b] for b in bundles) - pooled_f1(
                per_arm[y][b] for b in bundles
            )
        else:
            point = pooled_f1(per_arm[name][b] for b in bundles)
        out[name] = Interval(point, quantile(values, 0.025), quantile(values, 0.975))
    return out
