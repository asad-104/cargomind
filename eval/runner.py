"""Evaluation runner (pre-registration §5 to §10).

Phase 4a: offline only. Two modes:
  --estimate        print calls, input tokens and minimum days per arm and per model under
                    the configured daily limits for a dev pass and a held-out pass; exit.
  --offline-smoke   run every arm end to end with the truth-answering fake model on the
                    given dev bundles (no API calls); prints scores.
There is no live-run option in this phase; live dev runs are added in 4b after approval.

Usage (repo root):
  PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.runner --estimate
  PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.runner --offline-smoke \\
      --bundles dev-02,dev-08
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cargomind.adapters.model.base import ChatRequest, ImagePart
from cargomind.config import Settings
from cargomind.pipeline.classification import classify
from cargomind.pipeline.prompts import (
    classification_image_v1,
    classification_v1,
    extraction_image_v1,
    extraction_v1,
)
from cargomind.pipeline.schemas import PAGE_SCHEMAS, SCHEMA_VERSION, json_schema
from cargomind.pipeline.types import DocType
from cargomind.services.model_gateway import estimate_input_tokens
from cargomind.services.versions import PIPELINE_VERSION
from eval import arms, guard, prompts
from eval.baseline import BASELINE_VERSION
from eval.oracle import DATASETS, load_truth
from eval.pagetext import PageText
from eval.stats import BOOTSTRAP_RESAMPLES, BOOTSTRAP_SEED
from eval.workspace import Workspace, offline_settings

NONCE = "e" * 32
RETRY_ALLOWANCE = 0.10  # upper bound for retries (pre-registration §10)
RENDER_PX = (1275, 1650)  # US Letter at the default 150 DPI


def _git(*args: str) -> str:
    try:
        return subprocess.run(  # noqa: S603 - fixed program, arguments from this module
            ["git", *args],  # noqa: S607 - fixed argv, no shell
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def hardware() -> dict[str, Any]:
    try:
        memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        memory = None
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "memory_bytes": memory,
        "python": platform.python_version(),
    }


def run_record(settings: Settings, split: str, listed: dict[str, str] | None) -> dict[str, Any]:
    manifest = json.loads((DATASETS / "manifest.json").read_text())
    return {
        "split": split,
        "git_commit": _git("rev-parse", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain")),
        "manifest_overall_sha256": manifest["overall_sha256"],
        "dataset_seed": manifest["seed"],
        "bootstrap": {"resamples": BOOTSTRAP_RESAMPLES, "seed": BOOTSTRAP_SEED},
        "hardware": hardware(),
        "models": {
            role: {
                "id": getattr(settings, f"gemini_{role}_model"),
                "verified_version": getattr(settings, f"gemini_{role}_verified_version"),
                "listed_version_expected": getattr(settings, f"gemini_{role}_listed_version"),
                "listed_version_seen": (listed or {}).get(
                    getattr(settings, f"gemini_{role}_model")
                ),
            }
            for role in ("primary", "second_arm")
        },
        "fallback": "never (evaluation mode)",
        "versions": {
            "pipeline": PIPELINE_VERSION,
            "schema": SCHEMA_VERSION,
            "prompts": [
                classification_v1.PROMPT_VERSION,
                classification_image_v1.PROMPT_VERSION,
                extraction_v1.PROMPT_VERSION,
                extraction_image_v1.PROMPT_VERSION,
                prompts.WHOLE_PROMPT_VERSION,
                prompts.WHOLE_IMAGE_PROMPT_VERSION,
                prompts.CHECKER_PROMPT_VERSION,
            ],
            "checker_schema": prompts.CHECKER_SCHEMA_VERSION,
            "baseline": BASELINE_VERSION,
        },
        "settings": {
            "temperature": settings.model_temperature,
            "page_image_route_A": "image",
            "attempts_per_page": settings.budget_attempts_per_page,
            "tolerances": {
                "line": str(settings.validation_line_tolerance),
                "total_per_line": str(settings.validation_total_tolerance_per_line),
                "weight_relative": str(settings.reconciliation_weight_relative_tolerance),
            },
        },
    }


# --- estimate --------------------------------------------------------------------------------


@dataclass
class Tally:
    requests: int = 0
    input_tokens: int = 0
    by_model: dict[str, list[int]] = field(default_factory=dict)

    def add(self, model: str, tokens: int, n: int = 1) -> None:
        self.requests += n
        self.input_tokens += tokens
        slot = self.by_model.setdefault(model, [0, 0])
        slot[0] += n
        slot[1] += tokens


def _request(
    messages: list[dict[str, str]], schema: dict[str, Any], images: int = 0
) -> ChatRequest:
    w, h = RENDER_PX
    return ChatRequest(
        messages=messages,
        schema_name="estimate",
        json_schema=schema,
        temperature=0,
        max_output_tokens=1,
        images=tuple(ImagePart("image/png", b"", w, h) for _ in range(images)),
    )


def estimate_split(
    split: str, settings: Settings, pagetext: PageText, heldout_unlock: str | None = None
) -> dict[str, Tally]:
    """Build every request each arm would send (locally) and estimate its input tokens with
    the gateway's own estimator. Counts only; no content is printed."""
    primary, gemma = settings.gemini_primary_model, settings.gemini_second_arm_model
    tallies = {arm: Tally() for arm in ("A", "G", "A-P", "C")}
    for folder in sorted(guard.split_dir(split, heldout_unlock).iterdir()):
        truth = load_truth(folder)
        checker_fields = 0
        for d in truth["documents"]:
            pages = pagetext.read(folder / d["file"])
            texts = [t for t, _ in pages]
            decision = classify(texts)
            doc_type = decision.doc_type or DocType.other_unknown
            if decision.doc_type is None:  # model classification (A and G)
                if any(t.strip() for t in texts):
                    req = _request(classification_v1.build_messages("\n".join(texts), NONCE), {})
                    tallies["A"].add(primary, estimate_input_tokens(req))
                    tallies["G"].add(gemma, estimate_input_tokens(req))
                else:
                    req = _request(classification_image_v1.build_messages(), {}, images=1)
                    tallies["A"].add(primary, estimate_input_tokens(req))
                    tallies["G"].add(gemma, estimate_input_tokens(req))
            if doc_type not in PAGE_SCHEMAS:
                continue
            schema = json_schema(PAGE_SCHEMAS[doc_type])
            n = len(pages)
            for i, (text, source) in enumerate(pages):
                if source == "text_layer":
                    req = _request(
                        extraction_v1.build_messages(doc_type, i + 1, n, text, NONCE), schema
                    )
                    tallies["A"].add(primary, estimate_input_tokens(req))
                    tallies["G"].add(gemma, estimate_input_tokens(req))
                else:
                    img = _request(
                        extraction_image_v1.build_messages(doc_type, i + 1, n), schema, images=1
                    )
                    tallies["A"].add(primary, estimate_input_tokens(img))
                    ocr = _request(
                        extraction_v1.build_messages(doc_type, i + 1, n, text, NONCE), schema
                    )
                    tallies["G"].add(gemma, estimate_input_tokens(ocr))
            if all(src == "text_layer" for _, src in pages):
                req = _request(prompts.whole_text_messages(doc_type, texts, NONCE), schema)
            else:
                req = _request(prompts.whole_image_messages(doc_type, n), schema, images=n)
            tallies["A-P"].add(primary, estimate_input_tokens(req))
            checker_fields += len(d["fields"])
        # C: A's normalized fields for the bundle; size approximated from the field count.
        payload = {
            "documents": [
                {
                    "page": 1,
                    "field": "line_items[0].description",
                    "value": "x" * 18,
                    "uncertain": False,
                }
            ]
            * checker_fields
        }
        req = _request(
            prompts.checker_messages(payload, NONCE, "0.01", "0.01", "0.5%"),
            prompts.CheckerAnswer.model_json_schema(),
        )
        tallies["C"].add(primary, estimate_input_tokens(req))
    return tallies


def _limits(settings: Settings, model: str) -> tuple[int, int, int]:
    role = "primary" if model == settings.gemini_primary_model else "second_arm"
    return (
        getattr(settings, f"gemini_{role}_rpm"),
        getattr(settings, f"gemini_{role}_tpm"),
        getattr(settings, f"gemini_{role}_rpd"),
    )


def estimate(
    settings: Settings, pagetext: PageText, heldout_unlock: str | None = None
) -> dict[str, Any]:
    """Dev pass always; the held-out pass only with the held-out unlock."""
    out: dict[str, Any] = {"retry_allowance": RETRY_ALLOWANCE, "splits": {}}
    per_model_total: dict[str, dict[str, float]] = {}
    plan = [("dev", 2)] + ([("heldout", 1)] if heldout_unlock is not None else [])
    for split, passes in plan:
        tallies = estimate_split(split, settings, pagetext, heldout_unlock)
        arms_out = {}
        models: dict[str, list[int]] = {}
        for arm, t in tallies.items():
            upper = math.ceil(t.requests * (1 + RETRY_ALLOWANCE)) if arm != "C" else t.requests * 3
            arms_out[arm] = {
                "requests": t.requests,
                "requests_upper": upper,
                "input_tokens": t.input_tokens,
                "input_tokens_upper": math.ceil(t.input_tokens * upper / max(t.requests, 1)),
            }
            for model, (n, tok) in t.by_model.items():
                slot = models.setdefault(model, [0, 0, 0, 0])
                slot[0] += n
                slot[1] += tok
                slot[2] += math.ceil(n * upper / max(t.requests, 1))
                slot[3] += math.ceil(tok * upper / max(t.requests, 1))
        model_out = {}
        for model, (n, tok, upper, tok_upper) in models.items():
            rpm, tpm, rpd = _limits(settings, model)
            model_out[model] = {
                "requests": n,
                "requests_upper": upper,
                "input_tokens": tok,
                "input_tokens_upper": tok_upper,
                "limits": {"rpm": rpm, "tpm": tpm, "rpd": rpd},
                "min_days": math.ceil(n / rpd),
                "min_days_upper": math.ceil(upper / rpd),
                "min_minutes_rpm_tpm": round(max(n / rpm, tok / tpm), 1),
            }
            tot = per_model_total.setdefault(
                model, {"requests": 0, "requests_upper": 0, "rpd": rpd}
            )
            tot["requests"] += n * passes
            tot["requests_upper"] += upper * passes
        out["splits"][split] = {"passes_planned": passes, "arms": arms_out, "models": model_out}
    out["plan_two_dev_passes_one_heldout"] = {
        m: {
            **v,
            "min_days": math.ceil(v["requests"] / v["rpd"]),
            "min_days_upper": math.ceil(v["requests_upper"] / v["rpd"]),
        }
        for m, v in per_model_total.items()
    }
    return out


def estimate_settings(root: Path) -> Settings:
    """Model IDs and limits from the environment (.env) if set, else the documented values.
    Reads no secret; makes no call."""
    env = Settings()
    s = offline_settings(root)
    return s.model_copy(
        update={
            k: getattr(env, k) or getattr(s, k)
            for k in Settings.model_fields
            if k.startswith("gemini_") and k != "gemini_api_key" and not k.endswith("_version")
        }
        | {
            "gemini_primary_model": env.gemini_primary_model or "gemini-3.5-flash-lite",
            "gemini_second_arm_model": env.gemini_second_arm_model or "gemma-4-31b-it",
        }
    )


def print_estimate(est: dict[str, Any]) -> None:
    for split, data in est["splits"].items():
        print(f"\n== {split} (one pass) ==")
        print(f"{'arm':5} {'requests':>9} {'(+retries)':>11} {'input tokens':>13}")
        for arm, a in data["arms"].items():
            print(f"{arm:5} {a['requests']:>9} {a['requests_upper']:>11} {a['input_tokens']:>13}")
        print("B, A-V, A-R: 0 requests (no model calls)")
        head = f"{'model':24} {'requests':>9} {'(+retries)':>11} {'tokens':>9} {'RPD':>6}"
        print(f"{head} {'days':>5} {'min wall (min)':>15}")
        for m, v in data["models"].items():
            days = f"{v['min_days']:>2}-{v['min_days_upper']:<2}"
            print(
                f"{m:24} {v['requests']:>9} {v['requests_upper']:>11} {v['input_tokens']:>9} "
                f"{v['limits']['rpd']:>6} {days} {v['min_minutes_rpm_tpm']:>15}"
            )
    title = "two dev passes + one held-out pass" if "heldout" in est["splits"] else "two dev passes"
    print(f"\n== plan: {title} ==")
    for m, v in est["plan_two_dev_passes_one_heldout"].items():
        days = f"{v['min_days']}-{v['min_days_upper']}"
        reqs = f"{v['requests']}-{v['requests_upper']}"
        print(f"{m:24} requests {reqs}  min days {days} at {v['rpd']} RPD")


# --- offline smoke ---------------------------------------------------------------------------


def offline_smoke(bundles: list[str], root: Path) -> dict[str, list[dict[str, Any]]]:
    from cargomind.adapters.model.fake import FakeModelAdapter
    from cargomind.services.processing import PipelineHandler
    from eval.fakes import TruthResponder

    primary, gemma = "gemini-3.5-flash-lite", "gemma-4-31b-it"
    base = offline_settings(
        root / "base",
        ai_provider="gemini",
        gemini_api_key="offline",
        gemini_primary_model=primary,
        gemini_primary_verified_version=primary,
        gemini_primary_listed_version="offline",
        gemini_second_arm_model=gemma,
        gemini_second_arm_verified_version=gemma,
        gemini_second_arm_listed_version="offline",
        model_backoff_base_seconds=0.001,
        model_backoff_cap_seconds=0.01,
        model_rate_limit_rps=10_000.0,  # the fake model is not rate limited
        gemini_primary_rpm=100_000,
        gemini_second_arm_rpm=100_000,
        gemini_second_arm_tpm=100_000_000,
    )
    folders = [DATASETS / "dev" / b for b in bundles]
    ws0 = Workspace(base)
    responder = TruthResponder(
        folders, PageText(ws0, cache=root / "pt"), PipelineHandler(ws0.container, lambda: None)
    )
    adapter = FakeModelAdapter(responder, provider="gemini", model_id=primary)
    listed: Callable[[], list[dict[str, Any]] | None] = lambda: [  # noqa: E731
        {"name": f"models/{primary}", "version": "offline"},
        {"name": f"models/{gemma}", "version": "offline"},
    ]
    ctx = arms.ArmContext(root / "run", "dev", folders, base, adapter, listed)
    (root / "run").mkdir(parents=True, exist_ok=True)
    (root / "run" / "run.json").write_text(
        json.dumps(run_record(base, "dev", {primary: "offline", gemma: "offline"}), indent=1)
    )
    return {
        "A": arms.run_workflow_arm(ctx, "A", primary, "image"),
        "B": arms.run_baseline(ctx),
        "G": arms.run_workflow_arm(ctx, "G", gemma, "tesseract"),
        "A-V": arms.run_no_validation(ctx),
        "A-R": arms.run_no_retry(ctx, primary),
        "A-P": arms.run_whole_document(ctx, primary),
        "C": arms.run_checker(ctx, primary),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--estimate", action="store_true")
    mode.add_argument("--offline-smoke", action="store_true")
    parser.add_argument("--bundles", default="dev-02,dev-08")
    parser.add_argument("--json", action="store_true", help="print JSON instead of tables")
    parser.add_argument(guard.FLAG, dest="heldout_unlock", default=None, help="Phase 7 only")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        if args.estimate:
            settings = estimate_settings(root)
            est = estimate(settings, PageText(Workspace(settings)), args.heldout_unlock)
            print(json.dumps(est, indent=1)) if args.json else print_estimate(est)
            return 0
        results = offline_smoke(args.bundles.split(","), root)
        for arm, rows in results.items():
            tp, fp, fn = (sum(r[k] for r in rows) for k in ("tp", "fp", "fn"))
            print(f"{arm:4} TP={tp} FP={fp} FN={fn}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
