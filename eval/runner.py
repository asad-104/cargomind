"""Evaluation runner (pre-registration §5 to §10).

Phase 4a: offline only. Two modes:
  --estimate        print calls, input tokens and minimum days per arm and per model under
                    the configured daily limits for a dev pass and a held-out pass; exit.
  --offline-smoke   run every arm end to end with the truth-answering fake model on the
                    given dev bundles (no API calls); prints scores.
  --live-dev        Phase 4b: approved live dev runs with hard caps (eval/live.py); dev only.
  --live-heldout    Phase 7 only: the single held-out run (pre-registration §16); needs the
                    full manifest hash and --confirm-single-heldout-run; prints no score.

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
    extraction_image_v2,
    extraction_v2,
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
                extraction_v2.PROMPT_VERSION,
                extraction_image_v2.PROMPT_VERSION,
                prompts.WHOLE_PROMPT_VERSION,
                prompts.WHOLE_IMAGE_PROMPT_VERSION,
                prompts.CHECKER_PROMPT_VERSION,
            ],
            "checker_schema": prompts.CHECKER_SCHEMA_VERSION,
            "baseline": BASELINE_VERSION,
        },
        "settings": {
            "temperature": settings.model_temperature,
            "max_output_tokens": settings.model_max_output_tokens,
            "max_output_tokens_whole_document_A-P": arms.EVAL_MAX_OUTPUT_TOKENS_WHOLE_DOCUMENT,
            "timeout_seconds": settings.model_timeout_seconds,
            "thinking": {
                role: settings.thinking_for(getattr(settings, f"gemini_{role}_model"))
                for role in ("primary", "second_arm")
            },
            # Base settings of every arm workspace; the route each arm actually used and
            # every workspace it opened are added at the end of the run ("arm_settings").
            "page_image_route_base": settings.page_image_route,
            "page_image_route_A_passed": ARM_ROUTE["A"],
            "render_dpi": settings.render_dpi,
            "min_text_layer_chars": settings.min_text_layer_chars,
            "budget_hard_cap_per_document": settings.budget_hard_cap_per_document,
            "budget_classification_calls_per_document": (
                settings.budget_classification_calls_per_document
            ),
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
    split: str,
    settings: Settings,
    pagetext: PageText,
    heldout_unlock: str | None = None,
    done: dict[str, set[str]] | None = None,
) -> dict[str, Tally]:
    """Build every request each arm would send (locally) and estimate its input tokens with
    the gateway's own estimator. Counts only; no content is printed."""
    primary, gemma = settings.gemini_primary_model, settings.gemini_second_arm_model
    tallies = {arm: Tally() for arm in ("A", "G", "A-P", "C")}
    finished = done or {}
    for folder in guard.bundle_folders(guard.split_dir(split, heldout_unlock)):
        truth = load_truth(folder)
        bundle = truth["bundle_id"]

        def add(arm: str, model: str, tokens: int, b: str = bundle) -> None:
            if b not in finished.get(arm, set()):  # remaining work only
                tallies[arm].add(model, tokens)

        checker_fields = 0
        for d in truth["documents"]:
            pages = pagetext.read(folder / d["file"])
            texts = [t for t, _ in pages]
            decision = classify(texts)
            doc_type = decision.doc_type or DocType.other_unknown
            if decision.doc_type is None:  # model classification (A and G)
                if any(t.strip() for t in texts):
                    req = _request(classification_v1.build_messages("\n".join(texts), NONCE), {})
                    add("A", primary, estimate_input_tokens(req))
                    add("G", gemma, estimate_input_tokens(req))
                else:
                    req = _request(classification_image_v1.build_messages(), {}, images=1)
                    add("A", primary, estimate_input_tokens(req))
                    add("G", gemma, estimate_input_tokens(req))
            if doc_type not in PAGE_SCHEMAS:
                continue
            schema = json_schema(PAGE_SCHEMAS[doc_type])
            n = len(pages)
            for i, (text, source) in enumerate(pages):
                if source == "text_layer":
                    req = _request(
                        extraction_v2.build_messages(doc_type, i + 1, n, text, NONCE), schema
                    )
                    add("A", primary, estimate_input_tokens(req))
                    add("G", gemma, estimate_input_tokens(req))
                else:
                    img = _request(
                        extraction_image_v2.build_messages(doc_type, i + 1, n), schema, images=1
                    )
                    add("A", primary, estimate_input_tokens(img))
                    ocr = _request(
                        extraction_v2.build_messages(doc_type, i + 1, n, text, NONCE), schema
                    )
                    add("G", gemma, estimate_input_tokens(ocr))
            if all(src == "text_layer" for _, src in pages):
                req = _request(prompts.whole_text_messages(doc_type, texts, NONCE), schema)
            else:
                req = _request(prompts.whole_image_messages(doc_type, n), schema, images=n)
            add("A-P", primary, estimate_input_tokens(req))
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
        add("C", primary, estimate_input_tokens(req))
    return tallies


def _limits(settings: Settings, model: str) -> tuple[int, int, int]:
    role = "primary" if model == settings.gemini_primary_model else "second_arm"
    return (
        getattr(settings, f"gemini_{role}_rpm"),
        getattr(settings, f"gemini_{role}_tpm"),
        getattr(settings, f"gemini_{role}_rpd"),
    )


def estimate(
    settings: Settings,
    pagetext: PageText,
    heldout_unlock: str | None = None,
    done: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    """Dev pass always; the held-out pass only with the held-out unlock."""
    out: dict[str, Any] = {"retry_allowance": RETRY_ALLOWANCE, "splits": {}}
    per_model_total: dict[str, dict[str, float]] = {}
    plan = [("dev", 2)] + ([("heldout", 1)] if heldout_unlock is not None else [])
    for split, passes in plan:
        tallies = estimate_split(split, settings, pagetext, heldout_unlock, done)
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


# --- live dev run (Phase 4b) --------------------------------------------------------------

RUNS = Path(__file__).resolve().parent / "runs"
#: B first (no model), then A, the arms computed from A, then the other model arms.
LIVE_ORDER = ("B", "A", "A-V", "A-R", "A-P", "C", "G")


def _done_bundles(run_dir: Path) -> dict[str, set[str]]:
    return {
        arm: {p.stem for p in (run_dir / arm / "bundles").glob("*.json")}
        for arm in LIVE_ORDER
        if (run_dir / arm / "bundles").exists()
    }


def run_in_order(
    arm_list: list[str],
    needs: dict[str, str],
    runners: dict[str, Callable[[], list[dict[str, Any]]]],
    n_bundles: int,
    run_dir: Path,
    primary: str,
    quiet: bool = False,
) -> dict[str, Any]:
    """Run arms in LIVE_ORDER. A cap, pause or circuit-breaker limit for one model stops
    only the arms that need that model; every arm ends up complete or incomplete with a
    reason (never silently skipped)."""
    from eval.live import CapReachedError

    stopped: dict[str, str] = {}  # model -> reason
    status: dict[str, Any] = {}
    for arm in [a for a in LIVE_ORDER if a in arm_list]:
        arm_model = needs.get(arm)
        if arm_model is not None and arm_model in stopped:
            status[arm] = {"state": "incomplete", "reason": f"not run: {stopped[arm_model]}"}
            print(f"{arm}: not run ({stopped[arm_model]})", flush=True)
            continue
        try:
            rows = runners[arm]()
        except (CapReachedError, arms.RunPausedError, arms.BreakerLimitError) as exc:
            failed = getattr(exc, "model", None) or arm_model or primary
            stopped[failed] = f"{type(exc).__name__}: {exc}"
            rows = [json.loads(p.read_text()) for p in (run_dir / arm / "bundles").glob("*.json")]
            status[arm] = {"state": "incomplete", "bundles": len(rows), "reason": stopped[failed]}
            print(f"{arm}: stopped: {stopped[failed]}", flush=True)
            continue
        except arms.MixedVersionsError as exc:
            status[arm] = {"state": "stopped", "reason": str(exc)}
            print(f"{arm}: stopped: {exc}", flush=True)
            break
        state = "complete" if len(rows) == n_bundles else "incomplete"
        status[arm] = {"state": state, "bundles": len(rows)}
        if state == "incomplete":
            status[arm]["reason"] = "depends on A, which did not finish every bundle"
        if quiet:  # held-out: no score is printed before the single scoring run
            print(f"{arm:4} {state} bundles={len(rows)}", flush=True)
        else:
            tp, fp, fn = (sum(r[k] for r in rows) for k in ("tp", "fp", "fn"))
            print(f"{arm:4} {state} bundles={len(rows)} TP={tp} FP={fp} FN={fn}", flush=True)
        (run_dir / "status.json").write_text(json.dumps(status, indent=1))
    return status


def selected_totals(
    arms_est: dict[str, dict[str, int]], needs: dict[str, str], arm_list: list[str]
) -> dict[str, dict[str, int]]:
    """Per-model remaining requests and input tokens for the selected arms only (an arm
    that is not run, such as a dropped arm, never counts against a cap)."""
    out: dict[str, dict[str, int]] = {}
    for arm, est in arms_est.items():
        model = needs.get(arm)
        if model is None or arm not in arm_list:
            continue
        slot = out.setdefault(
            model,
            {"requests": 0, "requests_upper": 0, "input_tokens": 0, "input_tokens_upper": 0},
        )
        for key in slot:
            slot[key] += int(est.get(key, 0))
    return out


#: Held-out run (pre-registration §16). One run ID: a crash is resumed under the same ID,
#: and a finished run is never run again.
HELDOUT_RUN_ID = "heldout-1"
HELDOUT_ARMS = ["B", "A", "A-V", "A-R", "A-P", "C"]  # G dropped (§5)
#: §16 caps for the whole held-out run. Gemma and the fallback get 0 requests.
HELDOUT_PRIMARY_CAP = (420, 1_200_000)
CONFIRM_FLAG = "--confirm-single-heldout-run"
#: The page route each model arm passes to the frozen arm code (recorded as passed).
ARM_ROUTE = {"A": "image", "G": "tesseract"}


def measured_routes(run_dir: Path) -> dict[str, Any]:
    """The page route each model arm actually used, read back from its run database:
    for every page without a text layer, the prompt of each extraction call on it (image
    prompt or text prompt); for A-P, whole-document requests by prompt. Counts only."""
    import sqlite3

    out: dict[str, Any] = {}
    for arm in ("A", "G", "A-P"):
        db_path = run_dir / arm / "eval.db"
        if not db_path.exists():
            continue
        db = sqlite3.connect(db_path)
        try:
            prompts_used: dict[str, int] = {}
            if arm == "A-P":
                rows = db.execute(
                    "select prompt_version, count(*) from model_calls "
                    "where prompt_version like 'extract-whole%' group by 1"
                ).fetchall()
                prompts_used = {str(p): int(n) for p, n in rows}
                out[arm] = {"whole_document_requests_by_prompt": prompts_used}
                continue
            pages = db.execute(
                "select document_id, page_number from document_pages where source != 'text_layer'"
            ).fetchall()
            for doc_id, page in pages:
                for (prompt,) in db.execute(
                    "select prompt_version from model_calls where document_id = ? and page = ? "
                    "and prompt_version not like 'classify%'",
                    (doc_id, page),
                ):
                    prompts_used[str(prompt)] = prompts_used.get(str(prompt), 0) + 1
            kinds = {"image" if "image" in p else "tesseract" for p in prompts_used}
            out[arm] = {
                "pages_without_text_layer": len(pages),
                "extraction_calls_on_those_pages_by_prompt": prompts_used,
                "route_used": (
                    kinds.pop() if len(kinds) == 1 else ("none" if not kinds else "mixed")
                ),
            }
        finally:
            db.close()
    return out


def _live_run(
    *,
    split: str,
    folders: list[Path],
    settings: Settings,
    inner: Any,
    caps: dict[str, Any],
    run_dir: Path,
    arm_list: list[str],
    version_models: list[str],
    heldout_unlock: str | None,
    quiet: bool,
    caps_record: dict[str, int],
) -> int:
    """Shared live loop for --live-dev and --live-heldout. Checks the remaining estimate
    against the caps (no request), then makes one models.list and runs the listed-version
    check: on any mismatch it stops before any generation request. The run record stores
    the route and DPI of every workspace each arm actually opened, and the route measured
    from the run databases. With `quiet`, nothing about results is printed: progress
    shows only finished-bundle counts, pauses and usage."""
    from cargomind.services import model_versions
    from eval.live import CappedAdapter, Usage

    primary, gemma = settings.gemini_primary_model, settings.gemini_second_arm_model
    needs = {"A": primary, "A-P": primary, "C": primary, "G": gemma}
    run_dir.mkdir(parents=True, exist_ok=True)
    usage = Usage.load(run_dir / "usage.json")

    # 1. Remaining estimate (no calls) against the caps for the whole run.
    done = _done_bundles(run_dir)
    with tempfile.TemporaryDirectory() as tmp:
        est_settings = settings.model_copy(
            update={"data_dir": Path(tmp), "database_url": f"sqlite:///{tmp}/e.db"}
        )
        est = estimate(est_settings, PageText(Workspace(est_settings)), heldout_unlock, done)
    print("remaining work (bundles already finished per arm are excluded):")
    print_estimate(est)
    totals = selected_totals(est["splits"][split]["arms"], needs, arm_list)
    print(f"selected arms: {', '.join(arm_list)} (the cap check counts these arms only)")
    print(
        f"generation: temperature {settings.model_temperature}, max output tokens "
        f"{settings.model_max_output_tokens} (A-P {arms.EVAL_MAX_OUTPUT_TOKENS_WHOLE_DOCUMENT}), "
        f"thinking {settings.thinking_for(primary)} "
        f"(part of the response-cache key); request timeout {settings.model_timeout_seconds} s"
    )
    over = []
    for model, cap in caps.items():
        m = totals.get(model, {"requests": 0, "input_tokens": 0})
        used_r, used_t = usage.requests.get(model, 0), usage.input_tokens.get(model, 0)
        print(
            f"cap check {model}: used {used_r} requests / {used_t} tokens + remaining expected "
            f"{m['requests']} / {m['input_tokens']} (upper {m.get('requests_upper', 0)} / "
            f"{m.get('input_tokens_upper', 0)}) vs cap {cap.requests} / {cap.input_tokens}"
        )
        if used_r + m["requests"] > cap.requests or used_t + m["input_tokens"] > cap.input_tokens:
            over.append(model)
    if over:
        print(f"remaining estimate over cap for {over}; stop")
        return 2

    # 2. One models.list for the whole invocation; evaluation-start version check. On any
    #    mismatch, stop here: no generation request has been sent.
    adapter = CappedAdapter(inner, caps, usage)
    models = adapter.list_models_once()
    try:
        model_versions.check_for_evaluation(settings, models, version_models)
    except model_versions.EvaluationBlockedError as exc:
        print(f"listed-version check failed: {exc}; stop (no generation request sent)")
        (run_dir / "status.json").write_text(
            json.dumps({"state": "stopped", "reason": f"listed-version check: {exc}"}, indent=1)
        )
        return 2
    listed = model_versions.listed_versions(models)
    record = run_record(settings, split, {m: listed.get(m, "") for m in (primary, gemma)})
    record["caps"] = caps_record
    record["arms"] = arm_list
    record_path = run_dir / f"run-{len(list(run_dir.glob('run-*.json'))) + 1}.json"
    record_path.write_text(json.dumps(record, indent=1))

    def usage_line() -> str:
        parts = []
        for model, cap in caps.items():
            parts.append(
                f"{model} {usage.requests.get(model, 0)}/{cap.requests} req "
                f"{usage.input_tokens.get(model, 0)}/{cap.input_tokens} tok "
                f"5xx {usage.http_5xx.get(model, 0)}"
            )
        return " | ".join(parts)

    finished: dict[str, int] = {}

    def progress(message: str) -> None:
        if not quiet:
            print(f"[progress] {message} || {usage_line()}", flush=True)
            return
        # Held-out: never a score, bundle content or page detail; counts and pauses only.
        if message.startswith("[pause]"):
            print(f"{message} || {usage_line()}", flush=True)
        elif " done:" in message:
            arm = message.split()[0]
            finished[arm] = finished.get(arm, 0) + 1
            print(
                f"[progress] {arm} {finished[arm]}/{len(folders)} bundles done || {usage_line()}",
                flush=True,
            )

    def on_pause(event: dict[str, Any]) -> None:
        usage.pauses.append(event)
        usage.save()

    ctx = arms.ArmContext(
        run_dir,
        split,
        folders,
        settings,
        adapter,
        lambda: models,
        heldout_unlock=heldout_unlock,
        progress=progress,
        on_pause=on_pause,
    )
    adapter.after_request = lambda: arms.tick(ctx)

    # Record the settings of every workspace each arm actually opens (not fixed labels).
    observed: dict[str, list[dict[str, Any]]] = {}
    running: list[str] = []
    open_workspace = ctx.workspace

    def recording_workspace(name: str, **overrides: Any) -> Workspace:
        ws = open_workspace(name, **overrides)
        entry = {
            "workspace": name,
            "page_image_route": ws.settings.page_image_route,
            "render_dpi": ws.settings.render_dpi,
            "min_text_layer_chars": ws.settings.min_text_layer_chars,
        }
        seen = observed.setdefault(running[-1] if running else "-", [])
        if entry not in seen:
            seen.append(entry)
        return ws

    ctx.workspace = recording_workspace  # type: ignore[method-assign,assignment]

    def as_arm(arm: str, run: Callable[[], list[dict[str, Any]]]) -> Callable[[], Any]:
        def go() -> list[dict[str, Any]]:
            running.append(arm)
            try:
                return run()
            finally:
                running.pop()

        return go

    runners: dict[str, Callable[[], list[dict[str, Any]]]] = {
        "B": lambda: arms.run_baseline(ctx),
        "A": lambda: arms.run_workflow_arm(ctx, "A", primary, ARM_ROUTE["A"]),
        "A-V": lambda: arms.run_no_validation(ctx),
        "A-R": lambda: arms.run_no_retry(ctx, primary),
        "A-P": lambda: arms.run_whole_document(ctx, primary),
        "C": lambda: arms.run_checker(ctx, primary),
        "G": lambda: arms.run_workflow_arm(ctx, "G", gemma, ARM_ROUTE["G"]),
    }
    runners = {arm: as_arm(arm, run) for arm, run in runners.items()}
    status = run_in_order(arm_list, needs, runners, len(folders), run_dir, primary, quiet)
    (run_dir / "status.json").write_text(json.dumps(status, indent=1))
    record["arm_settings"] = {
        "route_passed_by_runner": {a: r for a, r in ARM_ROUTE.items() if a in arm_list},
        "workspaces_opened": observed,
        "measured_from_run_databases": measured_routes(run_dir),
    }
    record_path.write_text(json.dumps(record, indent=1))
    print(
        json.dumps({k: v for k, v in usage.__dict__.items() if k != "path"}, indent=1, default=str)
    )
    return 0 if all(v.get("state") == "complete" for v in status.values()) else 3


def live_dev(run_id: str, arm_list: list[str], caps_arg: dict[str, int]) -> int:
    """Dev split only, hard caps per model for the whole pass (eval/live.py). Hitting one
    model's cap (or its daily quota, or the circuit-breaker limit) stops only the arms that
    need that model; arms that cannot finish are reported as incomplete. Resumable."""
    from cargomind.adapters.model.gemini import GeminiAdapter
    from cargomind.main import build_adapter
    from eval.live import Cap

    settings = arms.pin_generation(Settings())
    if not settings.model_configured:
        print("model not configured; stop")
        return 2
    try:
        arms.check_frozen_model(settings)
    except arms.FrozenModelMismatchError as exc:
        print(f"{exc}; stop")
        return 2
    primary, gemma = settings.gemini_primary_model, settings.gemini_second_arm_model
    caps = {
        primary: Cap(caps_arg["primary_requests"], caps_arg["primary_tokens"]),
        gemma: Cap(caps_arg["gemma_requests"], caps_arg["gemma_tokens"]),
    }
    inner = build_adapter(settings)
    assert isinstance(inner, GeminiAdapter)  # noqa: S101
    return _live_run(
        split="dev",
        folders=guard.bundle_folders(guard.split_dir("dev", None)),
        settings=settings,
        inner=inner,
        caps=caps,
        run_dir=RUNS / run_id,
        arm_list=arm_list,
        version_models=[primary, gemma],
        heldout_unlock=None,
        quiet=False,
        caps_record=caps_arg,
    )


def heldout_caps(settings: Settings) -> dict[str, Any]:
    """§16: primary 420 requests and 1,200,000 input tokens; Gemma and fallback 0."""
    from eval.live import Cap

    caps = {settings.gemini_primary_model: Cap(*HELDOUT_PRIMARY_CAP)}
    for other in (settings.gemini_second_arm_model, settings.gemini_fallback_model):
        if other and other not in caps:
            caps[other] = Cap(0, 0)
    return caps


def heldout_refusal(heldout_unlock: str | None, confirmed: bool, run_dir: Path) -> str | None:
    """Why the held-out run must not start, or None. Checked before any adapter exists."""
    if not confirmed:
        return f"the held-out run needs {CONFIRM_FLAG} (one run only, pre-registration §16)"
    try:
        guard.require_unlock([guard.HELDOUT], heldout_unlock)
    except guard.HeldoutLockedError as exc:
        return str(exc)
    status_path = run_dir / "status.json"
    if status_path.exists():
        status = json.loads(status_path.read_text())
        if status and all(
            isinstance(v, dict) and v.get("state") == "complete" for v in status.values()
        ):
            return f"{run_dir.name} is already complete; the held-out set is never run again"
    return None


def live_heldout(heldout_unlock: str | None, confirmed: bool) -> int:
    """Phase 7 only: the single held-out run (pre-registration §16) through the frozen arm
    code. Refuses without the full manifest hash and the confirmation flag; refuses a
    model other than the frozen one; stops before any generation request if the listed
    version differs. Resumes the same run after a crash. Prints no held-out content or
    score; scoring runs once afterwards with the frozen scorer (eval/report.py)."""
    from cargomind.adapters.model.gemini import GeminiAdapter
    from cargomind.main import build_adapter

    run_dir = RUNS / HELDOUT_RUN_ID
    refusal = heldout_refusal(heldout_unlock, confirmed, run_dir)
    if refusal is not None:
        print(f"{refusal}; stop")
        return 2
    settings = arms.pin_generation(Settings())
    if not settings.model_configured:
        print("model not configured; stop")
        return 2
    try:
        arms.check_frozen_model(settings)
    except arms.FrozenModelMismatchError as exc:
        print(f"{exc}; stop")
        return 2
    if run_dir.exists():
        print(f"resuming {HELDOUT_RUN_ID} from its run directory and cache (not a re-run)")
    inner = build_adapter(settings)
    assert isinstance(inner, GeminiAdapter)  # noqa: S101
    code = _live_run(
        split="heldout",
        folders=guard.bundle_folders(guard.split_dir("heldout", heldout_unlock)),
        settings=settings,
        inner=inner,
        caps=heldout_caps(settings),
        run_dir=run_dir,
        arm_list=HELDOUT_ARMS,
        version_models=[settings.gemini_primary_model],
        heldout_unlock=heldout_unlock,
        quiet=True,
        caps_record={
            "primary_requests": HELDOUT_PRIMARY_CAP[0],
            "primary_tokens": HELDOUT_PRIMARY_CAP[1],
            "gemma_requests": 0,
            "gemma_tokens": 0,
            "fallback_requests": 0,
        },
    )
    if code == 0:
        print(
            "held-out run complete. Score it once with the frozen scorer: python -m eval.report "
            f"--run-id {HELDOUT_RUN_ID} --split heldout {guard.FLAG} <manifest hash> --out <file>"
        )
    return code


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--estimate", action="store_true")
    mode.add_argument("--offline-smoke", action="store_true")
    mode.add_argument("--live-dev", action="store_true", help="Phase 4b: dev split, hard caps")
    mode.add_argument(
        "--live-heldout", action="store_true", help="Phase 7: the single held-out run (§16)"
    )
    parser.add_argument("--run-id", default="dev-pass-1")
    parser.add_argument("--arms", default=",".join(LIVE_ORDER))
    parser.add_argument("--cap-primary-requests", type=int, default=0)
    parser.add_argument("--cap-primary-tokens", type=int, default=0)
    parser.add_argument("--cap-gemma-requests", type=int, default=0)
    parser.add_argument("--cap-gemma-tokens", type=int, default=0)
    parser.add_argument("--bundles", default="dev-02,dev-08")
    parser.add_argument("--json", action="store_true", help="print JSON instead of tables")
    parser.add_argument(guard.FLAG, dest="heldout_unlock", default=None, help="Phase 7 only")
    parser.add_argument(CONFIRM_FLAG, dest="confirm_heldout", action="store_true")
    args = parser.parse_args()
    if args.live_heldout:
        return live_heldout(args.heldout_unlock, args.confirm_heldout)
    if args.live_dev:
        caps = {
            "primary_requests": args.cap_primary_requests,
            "primary_tokens": args.cap_primary_tokens,
            "gemma_requests": args.cap_gemma_requests,
            "gemma_tokens": args.cap_gemma_tokens,
        }
        return live_dev(args.run_id, args.arms.split(","), caps)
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
