"""Summarise a run directory into one JSON (metrics, bootstrap CIs, usage). Dev by default;
the held-out split only with the held-out unlock (Phase 7, scored once; §15).

Usage (repo root):
  PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.report --run-id dev-pass-1
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from cargomind.config import Settings
from cargomind.db.enums import ModelCallStatus
from cargomind.db.models import ModelCall
from eval import guard, metrics
from eval.arms import ArmContext
from eval.oracle import load_truth
from eval.stats import paired_bootstrap
from eval.workspace import Workspace

ARMS = ("A", "B", "G", "A-V", "A-R", "A-P", "C")
DIFFERENCES = [("A", "B"), ("A", "G"), ("A", "C"), ("A", "A-V"), ("A", "A-R"), ("A", "A-P")]
MODEL_ARMS = ("A", "G", "A-P", "C")
FIELD_ARMS = ("A", "B", "G", "A-R", "A-P")
#: Held-out page count (pre-registration §4); used only to project G's wall time.
HELDOUT_PAGES = 141


def _rows(run_dir: Path, arm: str) -> list[dict[str, Any]]:
    folder = run_dir / arm / "bundles"
    if not folder.exists():
        return []
    return [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))]


def gemma_errors(ws: Workspace, model: str) -> dict[str, Any]:
    """5xx share per HTTP request, and per logical call (a page attempt whose rows never
    succeeded after the gateway's retries), plus wall time per page."""
    with ws.container.session() as s:
        calls = list(
            s.scalars(
                select(ModelCall).where(ModelCall.model == model).order_by(ModelCall.created_at)
            )
        )
    sent = [c for c in calls if c.status != ModelCallStatus.cache_hit]
    server = [c for c in sent if c.error_code == "server_error"]
    groups: dict[tuple[Any, ...], list[ModelCall]] = defaultdict(list)
    for c in sent:
        groups[(c.job_id, c.document_id, c.page, c.attempt)].append(c)

    def ok(g: list[ModelCall]) -> bool:
        return any(c.status == ModelCallStatus.succeeded for c in g)

    # A call whose last request is the run's last request and did not succeed was still in
    # progress when the run stopped (B7, dev pass 1): it never "ended after retries", so it
    # is reported separately and excluded from the shares.
    ordered = sorted(groups.values(), key=lambda g: g[-1].created_at)
    open_at_stop = 1 if ordered and not ok(ordered[-1]) else 0
    completed = ordered[: len(ordered) - open_at_stop]
    logical = len(completed)
    failed_logical = sum(1 for g in completed if not ok(g))
    failed_5xx = sum(1 for g in completed if not ok(g) and g[-1] in server)
    times = [c.created_at for c in sent]
    wall = (max(times) - min(times)).total_seconds() if len(times) > 1 else 0.0
    pages = len({(c.document_id, c.page) for c in sent if c.page is not None})
    per_page = wall / pages if pages else None
    return {
        "http_requests": len(sent),
        "http_5xx": len(server),
        "http_5xx_share": len(server) / len(sent) if sent else None,
        "logical_calls": logical,
        "logical_open_at_stop": open_at_stop,
        "logical_failed_after_retries": failed_logical,
        "logical_failed_5xx_after_retries": failed_5xx,
        "logical_5xx_after_retries_share": failed_5xx / logical if logical else None,
        "wall_seconds": wall,
        "pages": pages,
        "seconds_per_page": per_page,
        "projected_heldout_hours": per_page * HELDOUT_PAGES / 3600 if per_page else None,
        "error_codes": dict(
            sorted(
                _count(
                    c.error_code or "-" for c in sent if c.status != ModelCallStatus.succeeded
                ).items()
            )
        ),
    }


def _count(values: Any) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return out


def build(
    run_dir: Path,
    settings: Settings,
    only: list[str] | None = None,
    split: str = "dev",
    heldout_unlock: str | None = None,
) -> dict[str, Any]:
    folders = guard.bundle_folders(guard.split_dir(split, heldout_unlock))
    if only is not None:
        folders = [f for f in folders if f.name in only]
    truths = {load_truth(f)["bundle_id"]: load_truth(f) for f in folders}
    ctx = ArmContext(run_dir, split, folders, settings, heldout_unlock=heldout_unlock)
    rows = {arm: _rows(run_dir, arm) for arm in ARMS}
    complete = {arm: r for arm, r in rows.items() if len(r) == len(truths)}
    out: dict[str, Any] = {
        "label": (
            "dev pass - not an evaluation result"
            if split == "dev"
            else "held-out run - scored once with the frozen scorer"
        ),
        "split": split,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "bundles": len(truths),
        "arms_complete": sorted(complete),
        # Any arm that started (its run folder exists) and did not finish every bundle is
        # listed, including one with no finished bundle (never silently omitted).
        "arms_incomplete": {
            a: len(r)
            for a, r in rows.items()
            if a not in complete and (r or (run_dir / a).exists())
        },
        "detection": {a: metrics.detection(r, truths) for a, r in complete.items()},
    }
    bundles = sorted(truths)
    per_arm = {
        a: {r["bundle_id"]: (r["tp"], r["fp"], r["fn"]) for r in rs} for a, rs in complete.items()
    }
    diffs = [(x, y) for x, y in DIFFERENCES if x in per_arm and y in per_arm]
    if per_arm:
        boot = paired_bootstrap(per_arm, bundles, diffs)
        out["bootstrap"] = {
            k: {"point": v.point, "low": v.low, "high": v.high} for k, v in boot.items()
        }
    out["fields"] = {}
    out["review_load"] = {}
    out["injection"] = {}
    for arm in FIELD_ARMS:
        if arm in complete:
            ws = ctx.workspace(arm)
            out["fields"][arm] = metrics.fields(ws, complete[arm], truths)
            out["review_load"][arm] = metrics.review_load(complete[arm])
            out["injection"][arm] = metrics.injection(ws, complete[arm], truths)
    out["model_calls"] = {}
    for arm in MODEL_ARMS:
        if rows[arm]:
            out["model_calls"][arm] = metrics.model_calls(ctx.workspace(arm))
    # Reported whenever G sent any request, even with no finished bundle (B7, dev pass 1).
    if rows["G"] or (run_dir / "G").exists():
        out["gemma"] = gemma_errors(ctx.workspace("G"), settings.gemini_second_arm_model)
    if rows["C"]:
        out["checker_schema_valid"] = sum(1 for r in rows["C"] if r.get("schema_valid"))
    usage = run_dir / "usage.json"
    if usage.exists():
        out["usage"] = json.loads(usage.read_text())
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default="dev-pass-1")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--split", choices=["dev", "heldout"], default="dev")
    parser.add_argument(guard.FLAG, dest="heldout_unlock", default=None, help="Phase 7 only")
    args = parser.parse_args()
    from eval.runner import RUNS

    report = build(
        RUNS / args.run_id, Settings(), split=args.split, heldout_unlock=args.heldout_unlock
    )
    text = json.dumps(report, indent=1, default=str)
    if args.out:
        args.out.write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
