"""Oracle check (Phase 4a, step 2): ground-truth field values go straight into the
production normalization, validation, reconciliation and exception generation; the
resulting exceptions are mapped to keys with the frozen table and scored against the
ground-truth keys. Required: F1 = 1.0 on every bundle and no false positives on clean and
near-miss bundles.

Usage (repo root):
  PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.oracle --split dev
  PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.oracle --split heldout
The held-out run prints only pass/fail counts, never content.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cargomind.services.results import FlatValue, Provenance
from cargomind.services.versions import PIPELINE_VERSION
from eval import guard
from eval.keys import Key
from eval.workspace import DocInput, Workspace, offline_settings

DATASETS = Path(__file__).resolve().parent / "datasets"
ORACLE_PROV = Provenance(
    provider="oracle",
    model="ground-truth",
    model_version="gen-v1",
    prompt_version="oracle",
    pipeline_version=PIPELINE_VERSION,
    schema_attempt=1,
)


#: Ground truth stores party values under the schema-v1 paths (the name only). Since
#: schema-v2 (B3, dev pass 1) the extraction paths are `<party>.name`; truth values are fed
#: to the pipeline and compared with extracted fields under these paths. This maps inputs;
#: it never changes a ground-truth key or the scorer.
TRUTH_PATHS: dict[str, str] = {"shipper": "shipper.name", "consignee": "consignee.name"}


def schema_path(path: str) -> str:
    return TRUTH_PATHS.get(path, path)


def load_truth(folder: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((folder / "truth.json").read_text())
    return data


def truth_keys(truth: dict[str, Any]) -> set[Key]:
    return {(k["type"], k["field"], tuple(k["documents"])) for k in truth["discrepancies"]}


def truth_inputs(folder: Path, truth: dict[str, Any]) -> list[DocInput]:
    docs = []
    for d in truth["documents"]:
        pages: list[list[FlatValue]] = [[] for _ in range(d["pages"])]
        for f in d["fields"]:
            path = schema_path(f["path"])
            pages[f["page"] - 1].append(FlatValue(path, f["value"], f["value"]))
        docs.append(
            DocInput(d["doc_id"], d["doc_type"], folder / d["file"], pages, d["page_texts"])
        )
    return docs


@dataclass
class Score:
    tp: int
    fp: int
    fn: int

    @property
    def f1(self) -> float:
        denom = 2 * self.tp + self.fp + self.fn
        return 1.0 if denom == 0 else 2 * self.tp / denom


def compare(predicted: set[Key], truth: set[Key]) -> Score:
    return Score(len(predicted & truth), len(predicted - truth), len(truth - predicted))


def run(
    split: str, datasets: Path = DATASETS, heldout_unlock: str | None = None
) -> list[tuple[str, list[str], Score, set[Key], set[Key]]]:
    guard.require_unlock([datasets / split], heldout_unlock)
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        ws = Workspace(offline_settings(Path(tmp)))
        for folder in guard.bundle_folders(datasets / split):
            truth = load_truth(folder)
            scored = ws.score_values(truth["bundle_id"], truth_inputs(folder, truth), ORACLE_PROV)
            gt = truth_keys(truth)
            out.append(
                (
                    truth["bundle_id"],
                    truth["categories"],
                    compare(scored.predicted, gt),
                    scored.predicted,
                    gt,
                )
            )
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "heldout"], required=True)
    parser.add_argument(guard.FLAG, dest="heldout_unlock", default=None)
    args = parser.parse_args()
    rows = run(args.split, heldout_unlock=args.heldout_unlock)
    passed = [r for r in rows if r[2].f1 == 1.0 and r[2].fp == 0]
    if args.split == "heldout":  # counts only: no IDs, keys, values or categories
        print(
            json.dumps({"bundles": len(rows), "pass": len(passed), "fail": len(rows) - len(passed)})
        )
        return 0 if len(passed) == len(rows) else 1
    for bundle_id, cats, s, pred, gt in rows:
        line = f"{bundle_id} F1={s.f1:.3f} TP={s.tp} FP={s.fp} FN={s.fn} [{', '.join(cats)}]"
        print(line)
        for k in sorted(pred - gt):
            print(f"   FP {k}")
        for k in sorted(gt - pred):
            print(f"   FN {k}")
    tp = sum(r[2].tp for r in rows)
    fp = sum(r[2].fp for r in rows)
    fn = sum(r[2].fn for r in rows)
    pooled = Score(tp, fp, fn)
    print(
        json.dumps(
            {
                "bundles": len(rows),
                "pass": len(passed),
                "pooled_f1": round(pooled.f1, 4),
                "tp": tp,
                "fp": fp,
                "fn": fn,
            }
        )
    )
    return 0 if len(passed) == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
