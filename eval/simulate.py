"""CI-width simulation (pre-registration §9), run before freezing.

Predictions are simulated over the held-out bundle structure, using counts only: the
number of ground-truth keys per bundle and the number of candidate checks per bundle (one
per document pair and shared reconciliation field, plus the within-document rules that
apply). For each assumed rate pair:
- every ground-truth key is missed independently with probability `miss`;
- every candidate check that is not a ground-truth key becomes a false positive
  independently with probability `fp`.
Each simulated dataset goes through the same paired bundle bootstrap as the real
analysis, and the 95% half-widths are averaged over the simulations. For the A - B
difference, the two arms' errors are simulated independently. Real errors are likely
positively correlated (both arms see the same documents), which would narrow the
difference interval, so the reported difference widths are conservative.

Usage (repo root):
  PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.simulate
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from itertools import combinations
from typing import Any

from cargomind.pipeline.reconciliation import FIELD_MAP
from eval import guard
from eval.oracle import load_truth
from eval.stats import Counts, paired_bootstrap

SIM_SEED = 4242
SIMULATIONS = 200
RESAMPLES = 2000  # per simulated dataset; the frozen analysis uses 10,000

SINGLE = [(m, f) for m in (0.05, 0.10, 0.20, 0.30) for f in (0.002, 0.01, 0.02)]
DIFFERENCES = [
    ((0.10, 0.002), (0.20, 0.01)),
    ((0.10, 0.002), (0.30, 0.02)),
    ((0.05, 0.002), (0.10, 0.002)),
    ((0.20, 0.01), (0.20, 0.01)),
]


def structure(split: str = "heldout", heldout_unlock: str | None = None) -> list[tuple[int, int]]:
    """(ground-truth keys, candidate checks) per bundle. Counts only."""
    out = []
    for folder in guard.bundle_folders(guard.split_dir(split, heldout_unlock)):
        truth = load_truth(folder)
        docs = truth["documents"]
        checks = 0
        for a, b in combinations(docs, 2):
            for spec in FIELD_MAP.values():
                types = {t.value for t in spec.doc_types}
                checks += int(a["doc_type"] in types and b["doc_type"] in types)
        for d in docs:
            checks += 2 if d["doc_type"] == "commercial_invoice" else 0  # line, total
            checks += (
                1
                if d["doc_type"] in {"commercial_invoice", "packing_list", "bill_of_lading"}
                else 0
            )
            checks += (
                1
                if d["doc_type"]
                in {"commercial_invoice", "packing_list", "bill_of_lading", "delivery_instruction"}
                else 0
            )
        keys = len(truth["discrepancies"])
        out.append((keys, max(checks - keys, 0)))
    return out


def _simulate(
    rng: random.Random, struct: list[tuple[int, int]], miss: float, fp: float
) -> list[Counts]:
    rows = []
    for keys, negatives in struct:
        tp = sum(1 for _ in range(keys) if rng.random() >= miss)
        fps = sum(1 for _ in range(negatives) if rng.random() < fp)
        rows.append((tp, fps, keys - tp))
    return rows


def run(
    simulations: int = SIMULATIONS,
    resamples: int = RESAMPLES,
    split: str = "heldout",
    heldout_unlock: str | None = None,
) -> dict[str, Any]:
    struct = structure(split, heldout_unlock)
    bundles = [f"b{i}" for i in range(len(struct))]
    rng = random.Random(SIM_SEED)  # noqa: S311 - simulation, recorded seed
    single = []
    for miss, fp in SINGLE:
        widths, points = [], []
        for _ in range(simulations):
            arm = dict(zip(bundles, _simulate(rng, struct, miss, fp), strict=True))
            ci = paired_bootstrap(
                {"X": arm}, bundles, resamples=resamples, seed=rng.randrange(2**31)
            )
            widths.append(ci["X"].half_width)
            points.append(ci["X"].point)
        single.append(
            {
                "miss": miss,
                "fp": fp,
                "f1_mean": statistics.mean(points),
                "half_width_mean": statistics.mean(widths),
                "half_width_p90": sorted(widths)[int(0.9 * len(widths))],
            }
        )
    diffs = []
    for (ma, fa), (mb, fb) in DIFFERENCES:
        widths, points, excludes_zero = [], [], 0
        for _ in range(simulations):
            a = dict(zip(bundles, _simulate(rng, struct, ma, fa), strict=True))
            b = dict(zip(bundles, _simulate(rng, struct, mb, fb), strict=True))
            ci = paired_bootstrap(
                {"A": a, "B": b},
                bundles,
                [("A", "B")],
                resamples=resamples,
                seed=rng.randrange(2**31),
            )
            d = ci["A - B"]
            widths.append(d.half_width)
            points.append(d.point)
            excludes_zero += int(d.low > 0)
        diffs.append(
            {
                "A": {"miss": ma, "fp": fa},
                "B": {"miss": mb, "fp": fb},
                "diff_mean": statistics.mean(points),
                "half_width_mean": statistics.mean(widths),
                "share_ci_above_zero": excludes_zero / simulations,
            }
        )
    keys = [k for k, _ in struct]
    return {
        "structure": {
            "bundles": len(struct),
            "ground_truth_keys": sum(keys),
            "keys_per_bundle_max": max(keys),
            "candidate_checks_total": sum(n for _, n in struct),
        },
        "simulations": simulations,
        "resamples": resamples,
        "seed": SIM_SEED,
        "single_arm": single,
        "difference": diffs,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--simulations", type=int, default=SIMULATIONS)
    parser.add_argument("--resamples", type=int, default=RESAMPLES)
    parser.add_argument("--split", choices=["dev", "heldout"], default="dev")
    parser.add_argument(guard.FLAG, dest="heldout_unlock", default=None)
    args = parser.parse_args()
    out = run(args.simulations, args.resamples, args.split, args.heldout_unlock)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
