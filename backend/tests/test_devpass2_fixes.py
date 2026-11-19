"""Fixes after dev pass 2 (docs/evaluation/dev-pass-2.md: a1, a2 and the B6 remainder).

Each test was written first and failed on the code of commit 74dc6b7; it passes with the
fix. General behaviour only; no test depends on a dev bundle's content (one dev bundle is
used as generic input where a whole evaluation run is needed).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from cargomind.adapters.model.base import ChatRequest, ChatResult
from cargomind.adapters.model.fake import FakeModelAdapter
from cargomind.db.enums import ModelCallStatus
from cargomind.db.models import ModelCall, ShipmentException
from cargomind.pipeline import normalization as nz
from cargomind.pipeline.schemas import field_kind
from cargomind.pipeline.types import DocType, DocumentView, FieldRecord, RuleResult
from cargomind.pipeline.validation import ValidationConfig, validate_document
from cargomind.services import model_gateway as mg
from cargomind.services.model_gateway import CallContext

# Fixtures reused from other modules (injected by pytest).
from tests.test_adapters_gateway import gateway_env  # noqa: F401
from tests.test_pipeline_e2e import e2e  # noqa: F401

pytestmark = pytest.mark.unit

CLASSIFY = "document_classification"


# --- a1: output-token limit, truncated answers, generation settings in the cache key -------


def test_app_default_output_limit_is_8192() -> None:
    from cargomind.config import Settings

    assert Settings.model_fields["model_max_output_tokens"].default == 8192


def test_evaluation_pins_8192_output_tokens_whatever_the_environment(tmp_path: Path) -> None:
    from eval import arms, oracle
    from tests.test_eval_runner import _listed, _settings

    base = _settings(tmp_path / "base").model_copy(update={"model_max_output_tokens": 2048})
    ctx = arms.ArmContext(
        tmp_path / "run", "dev", [oracle.DATASETS / "dev" / "dev-01"], base, None, _listed
    )
    assert ctx.settings.model_max_output_tokens == 8192
    assert ctx.workspace("A").settings.model_max_output_tokens == 8192


@pytest.mark.api
def test_evaluation_output_limits_per_arm(tmp_path: Path) -> None:
    """A and C ask for 8,192 output tokens; whole-document (A-P) requests ask for 16,384
    (Phase 4c, pre-registration §14), whatever the environment says."""
    from cargomind.services.processing import PipelineHandler
    from eval import arms, oracle
    from eval.fakes import TruthResponder
    from eval.pagetext import PageText
    from eval.workspace import Workspace
    from tests.test_eval_runner import PRIMARY, _listed, _settings

    folders = [oracle.DATASETS / "dev" / "dev-01"]
    base = _settings(tmp_path / "base").model_copy(update={"model_max_output_tokens": 2048})
    ws0 = Workspace(base)
    responder = TruthResponder(
        folders, PageText(ws0, cache=tmp_path / "pt"), PipelineHandler(ws0.container, lambda: None)
    )
    adapter = FakeModelAdapter(responder, provider="gemini", model_id=PRIMARY)
    ctx = arms.ArmContext(tmp_path / "run", "dev", folders, base, adapter, _listed)

    def limits(run: Any) -> set[int]:
        start = len(adapter.calls)
        run()
        sent = [c.request for c in adapter.calls[start:] if c.request is not None]
        work = [r for r in sent if r.schema_name != CLASSIFY]
        assert work
        return {r.max_output_tokens for r in work}

    assert limits(lambda: arms.run_workflow_arm(ctx, "A", PRIMARY, "image")) == {8192}
    assert limits(lambda: arms.run_whole_document(ctx, PRIMARY)) == {16384}
    assert limits(lambda: arms.run_checker(ctx, PRIMARY)) == {8192}
    assert arms.EVAL_MAX_OUTPUT_TOKENS_WHOLE_DOCUMENT == 16384


def test_cache_key_changes_with_each_generation_setting() -> None:
    ctx = CallContext(None, None, 1, "extract-v2", "schema-v2", "f" * 64)
    gen = mg.generation_config
    key = mg.cache_key("gemini", "m", "v", ctx, gen(0.0, 8192, "MINIMAL"))
    assert key == mg.cache_key("gemini", "m", "v", ctx, gen(0.0, 8192, "MINIMAL"))
    for changed in (gen(0.0, 2048, "MINIMAL"), gen(0.2, 8192, "MINIMAL"), gen(0.0, 8192, "LOW")):
        assert mg.cache_key("gemini", "m", "v", ctx, changed) != key


@pytest.mark.api
def test_changed_generation_settings_never_replay_a_cached_response(gateway_env: Any) -> None:
    from tests.test_adapters_gateway import _request

    fake = FakeModelAdapter(lambda r: ChatResult("{}", 10, 2))
    gw, _, _ = gateway_env(fake)
    ctx = CallContext(None, None, 1, "extract-v2", "schema-v2", "e" * 64)
    small = replace(_request(), max_output_tokens=2048)
    large = replace(_request(), max_output_tokens=8192)
    assert not gw.chat(small, ctx).cache_hit
    assert gw.chat(small, ctx).cache_hit  # same settings: replayed
    assert not gw.chat(large, ctx).cache_hit  # new output limit: asked again
    assert not gw.chat(replace(large, temperature=0.5), ctx).cache_hit
    gw.settings = gw.settings.model_copy(update={"gemini_primary_thinking": "HIGH"})
    assert not gw.chat(large, ctx).cache_hit  # new thinking setting: asked again
    assert len(fake.calls) == 4


def _truncating(fake: Any) -> Any:
    def responder(request: ChatRequest) -> ChatResult:
        result: ChatResult = fake(request)
        if request.schema_name == CLASSIFY:
            return result
        return replace(result, finish_reason="MAX_TOKENS")

    return responder


@pytest.mark.api
def test_truncated_page_answer_fails_the_page_once_without_identical_retries(
    e2e: Any,
    db_session: Session,
) -> None:
    from tests.conftest import create_shipment, upload, wait_for
    from tests.helpers.fake_model import HonestFake
    from tests.helpers.files import make_text_pdf
    from tests.test_pipeline_e2e import packing_pages

    client, fake = e2e(_truncating(HonestFake()))
    sid = create_shipment(client)
    pages = packing_pages()
    doc = upload(client, sid, make_text_pdf(pages), "p.pdf").json()["id"]
    wait_for(
        lambda: client.get(f"/api/v1/documents/{doc}").json()["status"] in {"processed", "failed"},
        timeout=30,
    )
    extraction = [c for c in fake.calls if c.request and c.request.schema_name != CLASSIFY]
    assert len(extraction) == len(pages)  # one request per page, no identical retry
    db_session.expire_all()
    failures = list(
        db_session.scalars(
            select(ShipmentException).where(
                ShipmentException.shipment_id == sid,
                ShipmentException.source_type == "page_extraction_failure",
            )
        )
    )
    assert len(failures) == len(pages)
    assert all(f.explanation.startswith("output_truncated") for f in failures)
    calls = list(
        db_session.scalars(
            select(ModelCall).where(
                ModelCall.document_id == doc, ModelCall.status == ModelCallStatus.succeeded
            )
        )
    )
    page_calls = [c for c in calls if c.page is not None]
    assert page_calls and all(c.error_code == "output_truncated" for c in page_calls)
    assert all(c.output_status == "invalid" for c in page_calls)


def test_a_truncated_answer_is_never_accepted_even_if_it_parses() -> None:
    from cargomind.adapters.model.base import is_truncated

    assert is_truncated(ChatResult("{}", 1, 1, finish_reason="MAX_TOKENS"))
    assert not is_truncated(ChatResult("{}", 1, 1, finish_reason="STOP"))
    assert not is_truncated(ChatResult("{}", 1, 1))


@pytest.mark.api
def test_whole_document_and_checker_do_not_retry_a_truncated_answer(tmp_path: Path) -> None:
    from cargomind.services.processing import PipelineHandler
    from eval import arms, metrics, oracle
    from eval.fakes import TruthResponder
    from eval.pagetext import PageText
    from eval.workspace import Workspace
    from tests.test_eval_runner import PRIMARY, _listed, _settings

    folders = [oracle.DATASETS / "dev" / "dev-01"]
    base = _settings(tmp_path / "base")
    ws0 = Workspace(base)
    truth = TruthResponder(
        folders, PageText(ws0, cache=tmp_path / "pt"), PipelineHandler(ws0.container, lambda: None)
    )
    honest = FakeModelAdapter(truth, provider="gemini", model_id=PRIMARY)
    ctx = arms.ArmContext(tmp_path / "run", "dev", folders, base, honest, _listed)
    arms.run_workflow_arm(ctx, "A", PRIMARY, "image")
    cut = FakeModelAdapter(_truncating(truth), provider="gemini", model_id=PRIMARY)
    ctx.adapter = cut
    whole = arms.run_whole_document(ctx, PRIMARY)
    checked = arms.run_checker(ctx, PRIMARY)
    docs = len(oracle.load_truth(folders[0])["documents"])
    assert len(cut.calls) <= docs + 1  # at most one request per document and one checker
    assert whole and checked and checked[0]["schema_valid"] is False
    for arm in ("A-P", "C"):
        stats = metrics.model_calls(ctx.workspace(arm))
        assert stats["truncated_calls"] >= 1, arm
        assert stats["first_attempt"]["invalid_truncated"] == stats["truncated_calls"], arm


# --- a2: rules that aggregate across pages are not applicable when a page failed --------


CTX = nz.DocContext(None, None)


def _rec(path: str, raw: str, page: int) -> FieldRecord:
    n = nz.normalize(field_kind(path), raw, CTX)
    return FieldRecord("inv", page, path, raw, n.canonical, n.uncertain, n.reason)


def _invoice(failed: frozenset[int]) -> DocumentView:
    fields = [
        _rec("line_items[0].quantity", "2", 1),
        _rec("line_items[0].unit_price", "10.00", 1),
        _rec("line_items[0].line_total", "20.00", 1),
        _rec("invoice_total", "50.00", 3),  # the lines on the failed page 2 are unknown
    ]
    return DocumentView("inv", DocType.commercial_invoice, fields, failed_pages=failed)


def test_invoice_total_is_not_applicable_when_a_page_failed() -> None:
    by_rule = {
        o.rule_id: o for o in validate_document(_invoice(frozenset({2})), ValidationConfig())
    }
    total = by_rule["INV-TOT-001"]
    assert total.result == RuleResult.not_applicable
    assert total.explanation == "page 2 extraction failed"
    assert by_rule["INV-LINE-001"].result == RuleResult.passed  # one line: still checked


def test_invoice_total_still_fails_when_every_page_was_read() -> None:
    by_rule = {o.rule_id: o for o in validate_document(_invoice(frozenset()), ValidationConfig())}
    assert by_rule["INV-TOT-001"].result == RuleResult.failed


def test_invoice_total_on_a_failed_page_raises_no_exception() -> None:
    from cargomind.pipeline import exceptions as exc_rules

    outcomes = validate_document(_invoice(frozenset({2})), ValidationConfig())
    assert not [s for s in exc_rules.from_validation(outcomes) if "INV-TOT-001" in s.title]


# --- B6 remainder: attempt recorded on every call; A-P and C metrics from the database ---


@pytest.mark.api
def test_gateway_records_the_attempt_for_calls_without_a_page(gateway_env: Any) -> None:
    from tests.test_adapters_gateway import _calls, _request

    gw, factory, _ = gateway_env(FakeModelAdapter(lambda r: ChatResult("{}", 1, 1)))
    gw.chat(_request(), CallContext(None, None, None, "extract-whole-v2", attempt=2))
    (call,) = _calls(factory)
    assert call.attempt == 2


@pytest.mark.api
def test_whole_document_and_checker_first_attempt_metrics_come_from_the_database(
    tmp_path: Path,
) -> None:
    from cargomind.services.processing import PipelineHandler
    from eval import arms, metrics, oracle
    from eval.fakes import TruthResponder
    from eval.pagetext import PageText
    from eval.workspace import Workspace
    from tests.test_eval_runner import PRIMARY, _listed, _settings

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
    docs = len(oracle.load_truth(folders[0])["documents"])
    whole = metrics.model_calls(ctx.workspace("A-P"))["first_attempt"]
    checker = metrics.model_calls(ctx.workspace("C"))["first_attempt"]
    assert whole["valid"] == docs and checker["valid"] == 1


# --- Ablation consistency: a page with no usable answer is a failed page, as in A --------


def _first_answer_invalid(inner: Any) -> Any:
    """The first copy of each page request gets an invalid answer; repeats get the truth."""
    seen: set[str] = set()

    def responder(request: ChatRequest) -> ChatResult:
        result: ChatResult = inner(request)
        if request.schema_name == CLASSIFY:
            return result
        import hashlib
        import re

        # The data-block nonce changes on every attempt; the request is otherwise the same.
        text = re.sub(r'id="[^"]*"', "", repr(request.messages))
        key = hashlib.sha256(repr((text, [i.data for i in request.images])).encode()).hexdigest()
        if key in seen:
            return result
        seen.add(key)
        return replace(result, content="not json")

    return responder


def _whole_document_invalid(inner: Any) -> Any:
    def responder(request: ChatRequest) -> ChatResult:
        result: ChatResult = inner(request)
        system = request.messages[0]["content"] if request.messages else ""
        if "from a whole" in system:
            return replace(result, content="not json")
        return result

    return responder


def _ablation_failures(ctx: Any, arm: str) -> tuple[set[str], set[str]]:
    """(expected page keys of every extracted document, page-failure keys recorded)."""
    from cargomind.db.models import Document
    from cargomind.pipeline.schemas import PAGE_SCHEMAS

    with ctx.workspace(arm).container.session() as s:
        docs = list(s.scalars(select(Document)))
        expected = {
            f"{d.id}:p{p}"
            for d in docs
            if d.doc_type and DocType(d.doc_type.value) in PAGE_SCHEMAS
            for p in range(1, d.page_count + 1)
        }
        got = set(
            s.scalars(
                select(ShipmentException.source_id).where(
                    ShipmentException.source_type == "page_extraction_failure"
                )
            )
        )
    return expected, got


def _ablation_ctx(tmp_path: Path, wrap: Any) -> tuple[Any, Any]:
    from cargomind.services.processing import PipelineHandler
    from eval import arms, oracle
    from eval.fakes import TruthResponder
    from eval.pagetext import PageText
    from eval.workspace import Workspace
    from tests.test_eval_runner import PRIMARY, _listed, _settings

    folders = [oracle.DATASETS / "dev" / "dev-01"]
    base = _settings(tmp_path / "base")
    ws0 = Workspace(base)
    truth = TruthResponder(
        folders, PageText(ws0, cache=tmp_path / "pt"), PipelineHandler(ws0.container, lambda: None)
    )
    adapter = FakeModelAdapter(wrap(truth), provider="gemini", model_id=PRIMARY)
    ctx = arms.ArmContext(tmp_path / "run", "dev", folders, base, adapter, _listed)
    return ctx, PRIMARY


@pytest.mark.api
def test_no_retry_ablation_fails_a_page_whose_first_attempt_was_unusable(tmp_path: Path) -> None:
    from eval import arms

    ctx, model = _ablation_ctx(tmp_path, _first_answer_invalid)
    (a_row,) = arms.run_workflow_arm(ctx, "A", model, "image")
    assert a_row["fn"] == 0  # A recovered every page on its retry
    (row,) = arms.run_no_retry(ctx, model)
    expected, got = _ablation_failures(ctx, "A-R")
    assert expected and got == expected  # every page failed, exactly like A with one attempt
    assert not [k for k in row["predicted"] if k[0] == "missing_value"]


@pytest.mark.api
def test_whole_document_ablation_fails_every_page_of_an_unusable_document(
    tmp_path: Path,
) -> None:
    from eval import arms

    ctx, model = _ablation_ctx(tmp_path, _whole_document_invalid)
    arms.run_workflow_arm(ctx, "A", model, "image")
    (row,) = arms.run_whole_document(ctx, model)
    expected, got = _ablation_failures(ctx, "A-P")
    assert expected and got == expected
    assert not [k for k in row["predicted"] if k[0] == "missing_value"]


# --- Request timeout 120 s (answers up to 8,192 tokens) ---------------------------------


def test_request_timeout_is_120_seconds_for_app_and_evaluation(tmp_path: Path) -> None:
    from cargomind.config import Settings
    from eval import arms

    assert Settings.model_fields["model_timeout_seconds"].default == 120.0
    env = Settings(_env_file=None, model_timeout_seconds=60.0)
    assert arms.pin_generation(env).model_timeout_seconds == 120.0
