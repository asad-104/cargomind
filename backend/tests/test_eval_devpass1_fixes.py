"""Evaluation-side fixes after dev pass 1 (truth-v2, B3 baseline split, prompts v2, B6, B7).

Written first and run against the pre-fix commit (4c9b9a3), where each test failed; they
pass with the fixes. General behaviour only; no test depends on a particular dev bundle's
content (one dev bundle is used as generic input where a whole run is needed).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from cargomind.adapters.model.fake import FakeModelAdapter
from cargomind.db.enums import ModelCallStatus
from cargomind.db.models import ModelCall
from cargomind.pipeline.types import DocType
from cargomind.services.processing import PipelineHandler
from eval import arms, baseline, oracle, prompts
from eval.fakes import TruthResponder
from eval.generator.truth import discrepancies
from eval.generator.values import DocValues, Party
from eval.pagetext import PageText
from eval.workspace import Workspace
from tests.test_eval_runner import GEMMA, PRIMARY, _listed, _settings

pytestmark = pytest.mark.unit


# --- truth-v2: Missing value only for fields required on the document lacking them ------


def test_truth_v2_missing_value_only_for_required_fields() -> None:
    acme = Party("acme ltd", "Acme Ltd", ("1 Dock Road", "Hamburg"))
    invoice = DocValues(
        "d1",
        "commercial_invoice",
        parties={"consignee": acme},
        package_count=10,
        refs={"invoice_number": "INV-1"},
    )
    lading = DocValues("d2", "bill_of_lading", parties={"consignee": None})
    keys = {(k["type"], k["field"]) for k in discrepancies([invoice, lading])}
    assert ("missing_value", "consignee") in keys  # consignee is required on a B/L
    assert ("missing_value", "package_count") not in keys  # not required on a B/L


def test_generator_truth_and_pipeline_share_the_required_map() -> None:
    from cargomind.pipeline.reconciliation import REQUIRED_FIELDS
    from eval.generator import truth

    assert truth.REQUIRED_FIELDS is REQUIRED_FIELDS  # type: ignore[attr-defined]


# --- B3: the baseline splits parties like schema-v2 --------------------------------------


def test_baseline_splits_party_name_and_address() -> None:
    assert baseline.BASELINE_VERSION == "baseline-v2"
    text = "COMMERCIAL INVOICE\nShipper:\nAcme Ltd\n1 Dock Road\nHamburg 20457\nConsignee:\nB Co\n"
    got = {v.field_path: v.value for v in baseline.extract_page(DocType.commercial_invoice, text)}
    assert got["shipper.name"] == "Acme Ltd"
    assert got["shipper.address"] == "1 Dock Road\nHamburg 20457"
    assert got["consignee.name"] == "B Co"
    assert "shipper" not in got and "consignee" not in got


# --- prompts v2 (A-P and C) ---------------------------------------------------------------


def test_whole_document_prompt_v2_has_party_split_and_port_of_discharge() -> None:
    assert prompts.WHOLE_PROMPT_VERSION == "extract-whole-v2"
    assert prompts.WHOLE_IMAGE_PROMPT_VERSION == "extract-whole-image-v2"
    text = prompts.whole_text_messages(DocType.bill_of_lading, ["p1"], "n" * 32)[0]["content"]
    image = prompts.whole_image_messages(DocType.bill_of_lading, 1)[0]["content"]
    for system in (text, image):
        assert "port of discharge" in system and '"address"' in system


def test_checker_v2_states_the_required_fields_definition() -> None:
    assert prompts.CHECKER_PROMPT_VERSION == "checker-v2"
    system = prompts.checker_messages({"documents": {}}, "n" * 32, "0.01", "0.01", "0.5%")[0][
        "content"
    ]
    assert "type requires it" in system and "bill_of_lading: consignee" in system
    assert "name only" in system and "port and country" in system


# --- B6: A-P and C record output status ----------------------------------------------------


@pytest.mark.api
def test_whole_document_and_checker_calls_record_output_status(tmp_path: Path) -> None:
    folders = [oracle.DATASETS / "dev" / "dev-01"]
    base = _settings(tmp_path / "base")
    ws0 = Workspace(base)
    responder = TruthResponder(
        folders, PageText(ws0, cache=tmp_path / "pt"), PipelineHandler(ws0.container, lambda: None)
    )
    adapter = FakeModelAdapter(responder, provider="gemini", model_id=PRIMARY)
    ctx = arms.ArmContext(tmp_path / "run", "dev", folders, base, adapter, _listed)
    arms.run_workflow_arm(ctx, "A", PRIMARY, "image")
    arms.run_whole_document(ctx, PRIMARY)
    arms.run_checker(ctx, PRIMARY)
    for arm in ("A-P", "C"):
        with ctx.workspace(arm).container.session() as s:
            calls = list(
                s.scalars(select(ModelCall).where(ModelCall.status == ModelCallStatus.succeeded))
            )
        assert calls and all(c.output_status == "valid" for c in calls), arm


# --- B7: report lists started arms with no bundle; interrupted call is not "failed" -------


def _call(created: datetime, status: ModelCallStatus, page: int, error: str | None) -> ModelCall:
    return ModelCall(
        job_id=None,
        document_id=None,
        page=page,
        provider="gemini",
        model=GEMMA,
        model_version=GEMMA,
        prompt_version="extract-v2",
        latency_ms=1,
        status=status,
        error_code=error,
        attempt=1,
        created_at=created,
    )


def test_report_counts_an_interrupted_call_as_open_not_failed(tmp_path: Path) -> None:
    from eval import report

    ws = Workspace(_settings(tmp_path))
    t0 = datetime(2026, 11, 18, 8, 0, tzinfo=UTC)
    with ws.container.session() as s:
        s.add(_call(t0, ModelCallStatus.succeeded, 1, None))
        s.add(_call(t0 + timedelta(seconds=5), ModelCallStatus.failed, 2, "server_error"))
        s.commit()
    out: dict[str, Any] = report.gemma_errors(ws, GEMMA)
    assert out["logical_calls"] == 1 and out["logical_open_at_stop"] == 1
    assert out["logical_failed_after_retries"] == 0
    assert out["http_5xx"] == 1 and out["http_requests"] == 2


def test_report_lists_an_arm_that_started_but_finished_no_bundle(tmp_path: Path) -> None:
    from eval import report

    run_dir = tmp_path / "run"
    (run_dir / "G").mkdir(parents=True)
    settings = _settings(tmp_path / "s")
    out = report.build(run_dir, settings, only=["dev-01"])
    assert "G" in out["arms_incomplete"] and out["arms_incomplete"]["G"] == 0
