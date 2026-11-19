"""Held-out run mode (eval/runner.py --live-heldout; pre-registration §16).

Tested end to end on DEV bundles only, with the truth-answering fake model behind the
same capped adapter the live run uses. No held-out file is opened: the held-out guards are
checked with the lock alone, and the shared live loop runs on the dev split.
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
from typing import Any

import pytest

from cargomind.adapters.model.fake import FakeModelAdapter
from cargomind.services.processing import PipelineHandler
from eval import arms, guard, oracle, report, runner
from eval.fakes import TruthResponder
from eval.live import Cap
from eval.pagetext import PageText
from eval.workspace import Workspace
from tests.test_eval_runner import GEMMA, PRIMARY, _listed, _settings

pytestmark = pytest.mark.unit

#: dev-08 has scanned pages (page-image route); dev-02 is text-layer only.
BUNDLES = ["dev-02", "dev-08"]


class ListingFake(FakeModelAdapter):
    """The fake model plus models.list, as the capped adapter needs."""

    def __init__(self, responder: Any, listed: list[dict[str, Any]]) -> None:
        super().__init__(responder, provider="gemini", model_id=PRIMARY)
        self.listed = listed
        self.last_list_pages = 1
        self.list_calls = 0

    def list_models(self, max_pages: int = 1) -> list[dict[str, Any]]:
        self.list_calls += 1
        return self.listed


def _fake(root: Path, listed: list[dict[str, Any]]) -> tuple[ListingFake, Any, list[Path]]:
    settings = arms.pin_generation(_settings(root / "base"))
    folders = [oracle.DATASETS / "dev" / b for b in BUNDLES]
    ws0 = Workspace(settings)
    responder = TruthResponder(
        folders, PageText(ws0, cache=root / "pt"), PipelineHandler(ws0.container, lambda: None)
    )
    return ListingFake(responder, listed), settings, folders


def _run(root: Path, inner: ListingFake, settings: Any, folders: list[Path], **kw: Any) -> int:
    args: dict[str, Any] = {
        "split": "dev",
        "folders": folders,
        "settings": settings,
        "inner": inner,
        "caps": runner.heldout_caps(settings),
        "run_dir": root / "run",
        "arm_list": runner.HELDOUT_ARMS,
        "version_models": [PRIMARY],
        "heldout_unlock": None,
        "quiet": True,
        "caps_record": {},
    }
    args.update(kw)
    return runner._live_run(**args)


@pytest.fixture(scope="module")
def quiet_run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("heldout-mode")
    inner, settings, folders = _fake(root, _listed())
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = _run(root, inner, settings, folders)
    return {
        "code": code,
        "stdout": out.getvalue(),
        "run_dir": root / "run",
        "inner": inner,
        "settings": settings,
    }


def test_end_to_end_on_dev_bundles_completes_every_heldout_arm(quiet_run: dict[str, Any]) -> None:
    assert quiet_run["code"] == 0
    status = json.loads((quiet_run["run_dir"] / "status.json").read_text())
    assert set(status) == set(runner.HELDOUT_ARMS)
    assert all(v["state"] == "complete" and v["bundles"] == len(BUNDLES) for v in status.values())
    assert not (quiet_run["run_dir"] / "G").exists()  # G is dropped and never run


def test_quiet_run_prints_no_score_or_page_detail(quiet_run: dict[str, Any]) -> None:
    text = quiet_run["stdout"]
    for marker in ("TP=", "FP=", "FN=", " pages ", "dev-02", "dev-08"):
        assert marker not in text, marker
    assert "[progress] A 2/2 bundles done" in text


def test_caps_are_the_section_16_caps(quiet_run: dict[str, Any]) -> None:
    caps = runner.heldout_caps(quiet_run["settings"])
    assert caps[PRIMARY] == Cap(420, 1_200_000)
    assert caps[GEMMA] == Cap(0, 0)
    sent = [c.request for c in quiet_run["inner"].calls if c.request is not None]
    assert sent and all((r.model_id or PRIMARY) == PRIMARY for r in sent)


def test_run_record_stores_the_route_and_dpi_each_arm_actually_used(
    quiet_run: dict[str, Any],
) -> None:
    record = json.loads((quiet_run["run_dir"] / "run-1.json").read_text())
    used = record["arm_settings"]
    a_workspaces = {e["workspace"]: e for e in used["workspaces_opened"]["A"]}
    assert a_workspaces["A"]["page_image_route"] == "image"
    assert a_workspaces["A"]["render_dpi"] == 150
    assert {e["workspace"] for e in used["workspaces_opened"]["A-P"]} >= {"A-P"}
    assert all(e["page_image_route"] == "image" for e in used["workspaces_opened"]["A-P"])
    measured = used["measured_from_run_databases"]
    assert measured["A"]["pages_without_text_layer"] > 0  # dev-08 has scanned pages
    assert measured["A"]["route_used"] == "image"
    assert any("image" in p for p in measured["A-P"]["whole_document_requests_by_prompt"])
    assert record["settings"]["render_dpi"] == 150
    assert record["settings"]["page_image_route_base"] == "image"


def test_the_frozen_scorer_scores_the_run_afterwards(quiet_run: dict[str, Any]) -> None:
    summary = report.build(quiet_run["run_dir"], quiet_run["settings"], only=BUNDLES)
    assert set(summary["arms_complete"]) == set(runner.HELDOUT_ARMS)
    assert summary["detection"]["A"]["pooled"]["fn"] == 0  # the fake model answers truth


def test_listed_version_mismatch_stops_before_any_generation_request(tmp_path: Path) -> None:
    changed = [{"name": f"models/{PRIMARY}", "version": "v2"}]
    inner, settings, folders = _fake(tmp_path, changed)
    assert _run(tmp_path, inner, settings, folders) == 2
    assert inner.list_calls == 1
    assert not any(c.request for c in inner.calls)
    status = json.loads((tmp_path / "run" / "status.json").read_text())
    assert status["state"] == "stopped" and "listed-version" in status["reason"]


def test_estimate_over_cap_stops_before_models_list(tmp_path: Path) -> None:
    inner, settings, folders = _fake(tmp_path, _listed())
    assert _run(tmp_path, inner, settings, folders, caps={PRIMARY: Cap(1, 10)}) == 2
    assert inner.list_calls == 0 and not inner.calls


def test_heldout_refuses_without_hash_or_confirmation(tmp_path: Path) -> None:
    full = guard.manifest_hash()
    assert "confirm" in (runner.heldout_refusal(full, False, tmp_path / "r") or "")
    assert "locked" in (runner.heldout_refusal(None, True, tmp_path / "r") or "")
    assert "locked" in (runner.heldout_refusal(full[:12], True, tmp_path / "r") or "")
    assert runner.heldout_refusal(full, True, tmp_path / "r") is None
    # The entry point refuses before building any adapter or reading any held-out file.
    assert runner.live_heldout(None, True) == 2
    assert runner.live_heldout(full, False) == 2


def test_a_finished_heldout_run_is_never_run_again(tmp_path: Path) -> None:
    run_dir = tmp_path / runner.HELDOUT_RUN_ID
    run_dir.mkdir()
    done = {arm: {"state": "complete", "bundles": 30} for arm in runner.HELDOUT_ARMS}
    (run_dir / "status.json").write_text(json.dumps(done))
    assert "never run again" in (runner.heldout_refusal(guard.manifest_hash(), True, run_dir) or "")
    partial = dict(done, C={"state": "incomplete", "bundles": 12})
    (run_dir / "status.json").write_text(json.dumps(partial))
    assert runner.heldout_refusal(guard.manifest_hash(), True, run_dir) is None  # resume


def test_fake_requests_are_answered_from_dev_truth_only() -> None:
    # Guard against this test file ever pointing the fake at held-out bundles.
    assert all(b.startswith("dev-") for b in BUNDLES)
