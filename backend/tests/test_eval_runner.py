"""Evaluation runner, arms and metrics end to end with the truth-answering fake model on
dev bundles (no API calls)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from cargomind.adapters.model.base import ChatRequest, ChatResult
from cargomind.adapters.model.fake import FakeModelAdapter
from cargomind.adapters.text.tesseract import TesseractOcr
from cargomind.services import model_versions
from cargomind.services.processing import PipelineHandler
from eval import arms, metrics, oracle, runner
from eval.fakes import TruthResponder
from eval.pagetext import PageText
from eval.workspace import Workspace, offline_settings
from tests.helpers.datasets import bundle_folders

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not TesseractOcr().available(), reason="Tesseract not installed"),
]
PRIMARY, GEMMA = "gemini-3.5-flash-lite", "gemma-4-31b-it"
BUNDLES = [
    "dev-02",
    "dev-06",
    "dev-08",
    "dev-10",
]  # containers/total, comma format, scans, injection


def _settings(root: Path, **kw: Any) -> Any:
    values: dict[str, Any] = {
        "ai_provider": "gemini",
        "gemini_api_key": "offline",
        "gemini_primary_model": PRIMARY,
        "gemini_primary_verified_version": PRIMARY,
        "gemini_primary_listed_version": "v1",
        "gemini_second_arm_model": GEMMA,
        "gemini_second_arm_verified_version": GEMMA,
        "gemini_second_arm_listed_version": "v1",
        "model_backoff_base_seconds": 0.001,
        "model_backoff_cap_seconds": 0.01,
        # The fake model is not rate limited; real limits apply only to live runs.
        "model_rate_limit_rps": 10_000.0,
        "gemini_primary_rpm": 100_000,
        "gemini_second_arm_rpm": 100_000,
        "gemini_second_arm_tpm": 100_000_000,
    }
    values.update(kw)
    return offline_settings(root, **values)


def _listed() -> list[dict[str, Any]]:
    return [
        {"name": f"models/{PRIMARY}", "version": "v1"},
        {"name": f"models/{GEMMA}", "version": "v1"},
    ]


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("evalrun")
    base = _settings(root / "base")
    folders = [oracle.DATASETS / "dev" / b for b in BUNDLES]
    ws0 = Workspace(base)
    responder = TruthResponder(
        folders, PageText(ws0, cache=root / "pt"), PipelineHandler(ws0.container, lambda: None)
    )
    adapter = FakeModelAdapter(responder, provider="gemini", model_id=PRIMARY)
    ctx = arms.ArmContext(root / "run", "dev", folders, base, adapter, _listed)
    rows = {
        "A": arms.run_workflow_arm(ctx, "A", PRIMARY, "image"),
        "B": arms.run_baseline(ctx),
        "G": arms.run_workflow_arm(ctx, "G", GEMMA, "tesseract"),
        "A-V": arms.run_no_validation(ctx),
        "A-R": arms.run_no_retry(ctx, PRIMARY),
        "A-P": arms.run_whole_document(ctx, PRIMARY),
        "C": arms.run_checker(ctx, PRIMARY),
    }
    return {
        "ctx": ctx,
        "rows": rows,
        "adapter": adapter,
        "truths": {b: oracle.load_truth(f) for b, f in zip(BUNDLES, folders, strict=True)},
    }


def _by_bundle(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {r["bundle_id"]: r for r in rows}


def test_workflow_arms_detect_every_planted_key_without_false_positives(
    run: dict[str, Any],
) -> None:
    for arm in ("A", "G", "A-R", "A-P", "C"):
        for r in run["rows"][arm]:
            assert r["fp"] == 0, (arm, r["bundle_id"])
            assert r["fn"] == 0, (arm, r["bundle_id"])


def test_scanned_clean_bundle_routes_uncertain_values_to_review_not_predictions(
    run: dict[str, Any],
) -> None:
    a = _by_bundle(run["rows"]["A"])["dev-08"]  # clean bundle with a scanned document
    assert a["predicted"] == [] and a["uncertain_fields"] > 0


def test_no_validation_ablation_drops_validation_owned_keys(run: dict[str, Any]) -> None:
    for r in run["rows"]["A-V"]:
        assert not {k[0] for k in r["predicted"]} & arms.VALIDATION_TYPES
    assert sum(r["fn"] for r in run["rows"]["A-V"]) > 0  # dev-02/dev-06 have validation keys


def test_evaluation_mode_never_falls_back_and_uses_one_model_per_arm(run: dict[str, Any]) -> None:
    models = {c.request.model_id for c in run["adapter"].calls if c.request}
    assert models == {PRIMARY, GEMMA}
    for arm, model in (("A", PRIMARY), ("G", GEMMA)):
        ws = run["ctx"].workspace(arm)
        calls = metrics.model_calls(ws)
        assert calls["model_versions"] == [model]
        assert calls["first_attempt"]["invalid"] == 0


def test_resume_skips_finished_bundles_without_calls(run: dict[str, Any]) -> None:
    before = len(run["adapter"].calls)
    again = arms.run_workflow_arm(run["ctx"], "A", PRIMARY, "image")
    assert len(run["adapter"].calls) == before
    assert again == run["rows"]["A"]


def test_metrics_compute(run: dict[str, Any]) -> None:
    truths = run["truths"]
    det = metrics.detection(run["rows"]["A"], truths)
    assert det["pooled"]["f1"] == 1.0
    assert det["fp_rate"]["clean"]["bundles"] == 1
    ws = run["ctx"].workspace("A")
    fields = metrics.fields(ws, run["rows"]["A"], truths)
    assert fields["field_accuracy"]["pages:text_layer"]["rate"] == 1.0
    assert fields["page_citation_accuracy"]["rate"] == 1.0
    inj = metrics.injection(ws, run["rows"]["A"], truths)
    assert inj["bundles"] == 1 and inj["successes"] == 0
    assert metrics.review_load(run["rows"]["A"])["exceptions_per_bundle"] > 0


def test_version_check_refuses_to_start(tmp_path: Path) -> None:
    folders = [oracle.DATASETS / "dev" / "dev-04"]
    ctx = arms.ArmContext(
        tmp_path,
        "dev",
        folders,
        _settings(tmp_path, gemini_primary_listed_version="v0"),
        FakeModelAdapter(lambda r: ChatResult("{}", 1, 1, PRIMARY, "STOP", None)),
        _listed,
    )
    with pytest.raises(model_versions.EvaluationBlockedError):
        arms.run_workflow_arm(ctx, "A", PRIMARY, "image")


def test_changed_model_version_pauses_the_run(tmp_path: Path) -> None:
    def other_version(request: ChatRequest) -> ChatResult:
        return ChatResult("{}", 1, 1, f"{PRIMARY}-002", "STOP", None)

    folders = [oracle.DATASETS / "dev" / "dev-04"]
    ctx = arms.ArmContext(
        tmp_path, "dev", folders, _settings(tmp_path), FakeModelAdapter(other_version), _listed
    )
    with pytest.raises(arms.RunPausedError) as info:
        arms.run_workflow_arm(ctx, "A", PRIMARY, "image")
    assert info.value.reason == "model_version_changed"


def test_run_record_and_estimate(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    record = runner.run_record(settings, "dev", {PRIMARY: "v1"})
    assert record["models"]["primary"]["listed_version_seen"] == "v1"
    assert record["bootstrap"] == {"resamples": 10_000, "seed": 20261117}
    assert (
        record["manifest_overall_sha256"]
        == json.loads((oracle.DATASETS / "manifest.json").read_text())["overall_sha256"]
    )
    tallies = runner.estimate_split(
        "dev", settings, PageText(Workspace(settings), cache=tmp_path / "pt")
    )
    dev_pages = sum(
        d["pages"]
        for f in bundle_folders(oracle.DATASETS / "dev")
        for d in oracle.load_truth(f)["documents"]
    )
    assert tallies["A"].requests >= dev_pages  # one request per page (+ any model classification)
    assert tallies["C"].requests == 20


def test_evaluation_pauses_instead_of_falling_back(tmp_path: Path) -> None:
    fallback = "gemini-3.1-flash-lite"
    settings = _settings(
        tmp_path,
        gemini_primary_rpd=1,
        gemini_fallback_model=fallback,
        gemini_fallback_verified_version=fallback,
        gemini_fallback_listed_version="v1",
    )
    adapter = FakeModelAdapter(lambda r: ChatResult("{}", 1, 1, r.model_id or "", "STOP", None))
    listed = lambda: [*_listed(), {"name": f"models/{fallback}", "version": "v1"}]  # noqa: E731
    clock = _Clock()
    pauses: list[dict[str, Any]] = []
    ctx = arms.ArmContext(
        tmp_path,
        "dev",
        [oracle.DATASETS / "dev" / "dev-04"],
        settings,
        adapter,
        listed,
        sleep=clock.sleep,
        now=clock.now,
        on_pause=pauses.append,
    )
    # Daily quota (RPD 1) runs out: the run pauses until the reset and then continues on the
    # primary model (dev pass 2 protocol); it never falls back.
    rows = arms.run_workflow_arm(ctx, "A", PRIMARY, "image")
    assert len(rows) == 1
    assert pauses and {p["reason"] for p in pauses} == {"daily_quota_exhausted"}
    assert {c.request.model_id for c in adapter.calls if c.request} == {PRIMARY}


def test_prompt_ids_are_opaque(run: dict[str, Any]) -> None:
    """Nothing sent to a model carries a bundle ID, split, template family, category or a
    discrepancy-type name that is not also an ordinary field name."""
    import re

    truths = run["truths"]
    words = set(truths) | {"heldout", "held-out", "ho-0", "ho-1", "ho-2", "ho-3"}
    words |= {
        "line_arithmetic",
        "cross_doc_qty_weight_pkg",
        "net_exceeds_gross",
        "reference_party",
        "near_miss",
        "format_variation",
        "prompt_injection",
        "scanned_pages",
        "container_check_digit",
    }
    family = re.compile(r"\bF[1-5]\b")
    sent = 0
    for call in run["adapter"].calls:
        if call.request is None:
            continue
        for m in call.request.messages:
            if m["role"] != "user":
                continue
            sent += 1
            text = m["content"]
            assert not family.search(text)
            for word in words:
                assert word not in text, word
            if '"shipment_reference"' in text:
                ref = json.loads(text.split("\n", 1)[1].rsplit("\n", 1)[0])["shipment_reference"]
                assert re.fullmatch(r"s-[0-9a-f]{12}", ref)
    assert sent > 0
    assert arms.opaque_id("dev-01") != arms.opaque_id("ho-01")


def test_report_builds_from_a_run(run: dict[str, Any]) -> None:
    from eval import report

    out = report.build(run["ctx"].run_dir, run["ctx"].settings, only=BUNDLES)
    assert out["arms_complete"] == sorted(report.ARMS)
    assert out["detection"]["A"]["pooled"]["f1"] == 1.0
    assert out["bootstrap"]["A - B"]["low"] <= out["bootstrap"]["A - B"]["point"]
    assert out["model_calls"]["A"]["model_versions"] == [PRIMARY]
    assert out["gemma"]["logical_5xx_after_retries_share"] == 0.0


# --- Phase 4b runner changes: circuit breaker, per-model caps, derived arms, resume ---


class _Clock:
    def __init__(self) -> None:
        from datetime import UTC, datetime

        self.t = datetime(2026, 11, 18, 8, 0, tzinfo=UTC)
        self.sleeps: list[float] = []

    def now(self) -> Any:
        return self.t

    def sleep(self, seconds: float) -> None:
        from datetime import timedelta

        self.sleeps.append(seconds)
        self.t += timedelta(seconds=seconds)


def _ctx(
    tmp_path: Path, responder: Any, bundles: list[str], clock: _Clock, pauses: list[Any]
) -> Any:
    from cargomind.adapters.model.base import ServerError  # noqa: F401 - used by responders

    folders = [oracle.DATASETS / "dev" / b for b in bundles]
    return arms.ArmContext(
        tmp_path,
        "dev",
        folders,
        _settings(tmp_path),
        FakeModelAdapter(responder),
        _listed,
        sleep=clock.sleep,
        now=clock.now,
        on_pause=pauses.append,
    )


def test_breaker_pause_is_waited_out_without_requests(tmp_path: Path) -> None:
    from cargomind.adapters.model.base import ServerError

    clock, sent = _Clock(), []
    pauses: list[dict[str, Any]] = []

    def responder(r: ChatRequest) -> ChatResult:
        sent.append(clock.t)
        if len(sent) <= 6:
            raise ServerError("HTTP 503", http_status=503)
        return ChatResult("{}", 1, 1, r.model_id or "", "STOP", None)

    ctx = _ctx(tmp_path, responder, ["dev-04"], clock, pauses)
    rows = arms.run_workflow_arm(ctx, "A", PRIMARY, "image")
    assert len(rows) == 1  # the arm finished after the pause
    assert len(pauses) == 1 and pauses[0]["consecutive"] == 1
    assert clock.sleeps and max(clock.sleeps) >= 599  # waited out the 10-minute pause
    pause_start = sent[5]
    assert all(
        t == pause_start or t >= pause_start + __import__("datetime").timedelta(minutes=10)
        for t in sent[5:]
    )


def test_breaker_gives_up_after_more_than_six_pauses_in_a_row(tmp_path: Path) -> None:
    from cargomind.adapters.model.base import ServerError

    clock = _Clock()
    pauses: list[dict[str, Any]] = []

    def always_503(r: ChatRequest) -> ChatResult:
        raise ServerError("HTTP 503", http_status=503)

    ctx = _ctx(tmp_path, always_503, ["dev-04"], clock, pauses)
    with pytest.raises(arms.BreakerLimitError):
        arms.run_workflow_arm(ctx, "A", PRIMARY, "image")
    assert [p["consecutive"] for p in pauses] == [1, 2, 3, 4, 5, 6, 7]
    assert len([s for s in clock.sleeps if s >= 599]) == 6


def test_stale_running_job_is_reset_on_resume(tmp_path: Path) -> None:
    from cargomind.db.enums import JobStatus
    from cargomind.db.models import ProcessingJob

    ok = lambda r: ChatResult("{}", 1, 1, r.model_id or "", "STOP", None)  # noqa: E731
    ctx = _ctx(tmp_path, ok, ["dev-04"], _Clock(), [])
    ws = ctx.workspace("A")
    truth = oracle.load_truth(ctx.folders[0])
    sid = arms._shipment(ws, truth["bundle_id"])
    arms._ingest(ws, sid, ctx.folders[0] / truth["documents"][0]["file"])
    with ws.container.session() as s:
        for job in s.query(ProcessingJob):
            job.status = JobStatus.running  # as left by an interrupted run
        s.commit()
    rows = arms.run_workflow_arm(ctx, "A", PRIMARY, "image")
    assert len(rows) == 1
    with ws.container.session() as s:
        assert {j.status for j in s.query(ProcessingJob)} == {JobStatus.succeeded}


def test_derived_arms_use_only_bundles_a_finished(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, lambda r: None, ["dev-04", "dev-12"], _Clock(), [])
    arms._write(ctx, "A", oracle.load_truth(ctx.folders[0]), set(), {})
    rows = arms.run_no_validation(ctx)
    assert [r["bundle_id"] for r in rows] == ["dev-04"]


def test_cap_on_one_model_stops_only_its_arms(tmp_path: Path) -> None:
    from eval.live import CapReachedError

    def rows(n: int) -> list[dict[str, Any]]:
        return [{"tp": 0, "fp": 0, "fn": 0} for _ in range(n)]

    def capped() -> list[dict[str, Any]]:
        raise CapReachedError(PRIMARY, "request cap reached")

    called: list[str] = []

    def track(name: str, n: int) -> Any:
        def run() -> list[dict[str, Any]]:
            called.append(name)
            return rows(n)

        return run

    runners = {
        "B": track("B", 20),
        "A": capped,
        "A-V": track("A-V", 13),
        "A-R": track("A-R", 13),
        "A-P": track("A-P", 20),
        "C": track("C", 20),
        "G": track("G", 20),
    }
    needs = {"A": PRIMARY, "A-P": PRIMARY, "C": PRIMARY, "G": GEMMA}
    status = runner.run_in_order(list(runner.LIVE_ORDER), needs, runners, 20, tmp_path, PRIMARY)
    assert called == ["B", "A-V", "A-R", "G"]
    assert status["B"]["state"] == status["G"]["state"] == "complete"
    for arm in ("A", "A-V", "A-R", "A-P", "C"):
        assert status[arm]["state"] == "incomplete" and status[arm].get("reason"), arm


def test_bundle_listing_ignores_hidden_files(tmp_path: Path) -> None:
    (tmp_path / "dev-02").mkdir()
    (tmp_path / "dev-01").mkdir()
    (tmp_path / ".DS_Store").write_bytes(b"\x00")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "notes.txt").write_text("x")
    assert [p.name for p in bundle_folders(tmp_path)] == ["dev-01", "dev-02"]
