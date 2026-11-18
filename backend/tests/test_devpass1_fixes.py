"""Fixes after dev pass 1 (docs/evaluation/dev-pass-1.md, bugs B1-B5 and B8).

Each test here was written first and failed on the code of commit 4c9b9a3; it passes
with the fix. They test general behaviour only and never refer to a dev bundle.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from cargomind.adapters.model.base import ChatRequest, ChatResult, ServerError
from cargomind.pipeline import exceptions as exc_rules
from cargomind.pipeline import normalization as nz
from cargomind.pipeline import provenance
from cargomind.pipeline.reconciliation import (
    REQUIRED_FIELDS,
    ReconciliationConfig,
    compare_pair,
    reconcile,
)
from cargomind.pipeline.schemas import PAGE_SCHEMAS, SCHEMA_VERSION, field_kind, json_schema
from cargomind.pipeline.types import DocType, DocumentView, FieldRecord, RecStatus
from cargomind.services.results import flatten

# Fixtures reused from other modules (injected by pytest).
from tests.test_adapters_gateway import gateway_env  # noqa: F401
from tests.test_pipeline_e2e import e2e  # noqa: F401

pytestmark = pytest.mark.unit

RC = ReconciliationConfig()
CTX = nz.DocContext(None, None)
CI, PL, BL, PO = (
    DocType.commercial_invoice,
    DocType.packing_list,
    DocType.bill_of_lading,
    DocType.purchase_order,
)


def rec(doc: str, path: str, raw: str, page: int = 1) -> FieldRecord:
    n = nz.normalize(field_kind(path), raw, CTX)
    return FieldRecord(doc, page, path, raw, n.canonical, n.uncertain, n.reason)


def view(
    doc: str, doc_type: DocType, values: dict[str, str], failed: frozenset[int] = frozenset()
) -> DocumentView:
    return DocumentView(
        doc, doc_type, [rec(doc, k, v) for k, v in values.items()], failed_pages=failed
    )


# --- B1: failed pages are Not comparable; Missing value only for required fields ----------


def test_field_on_a_failed_page_is_not_comparable() -> None:
    packing = view("a", PL, {"gross_weight": "100 kg"})
    lading = view("b", BL, {}, failed=frozenset({1}))
    c = compare_pair("gross_weight", packing, lading, RC)
    assert c is not None and c.status == RecStatus.not_comparable
    assert "extraction failed on page 1" in c.explanation


def test_not_comparable_from_a_failed_page_raises_no_exception() -> None:
    comparisons = reconcile(
        [view("a", CI, {"consignee.name": "Acme Ltd"}), view("b", BL, {}, frozenset({1}))], RC
    )
    assert {c.status for c in comparisons} == {RecStatus.not_comparable}
    assert exc_rules.from_reconciliation(comparisons) == []  # owned by the page failure


def test_missing_value_only_when_the_field_is_required_on_the_missing_side() -> None:
    assert "gross_weight" not in REQUIRED_FIELDS[BL] and "consignee" in REQUIRED_FIELDS[BL]
    packing = view("a", PL, {"gross_weight": "100 kg", "origin": "Hamburg, Germany"})
    lading = view("b", BL, {"origin": "Hamburg, Germany"})
    assert compare_pair("gross_weight", packing, lading, RC) is None  # not required on BL
    invoice = view("c", CI, {"consignee.name": "Acme Ltd"})
    c = compare_pair("consignee", invoice, lading, RC)
    assert c is not None and c.status == RecStatus.missing_value and c.required_missing


# --- B3: party name and address split; reconcile on the name only ----------------------


def test_schema_v2_splits_parties_into_name_and_address() -> None:
    assert SCHEMA_VERSION == "schema-v2"
    party = json_schema(PAGE_SCHEMAS[CI])["properties"]["shipper"]
    ref = party.get("$ref", "")
    defs = json_schema(PAGE_SCHEMAS[CI])["$defs"]
    target = defs[ref.split("/")[-1]] if ref else party
    assert set(target["properties"]) == {"name", "address"}
    assert field_kind("shipper.name") == "party" and field_kind("consignee.address") == "address"


def test_flatten_gives_name_and_address_paths() -> None:
    blank = {"value": None, "excerpt": None}
    answer: dict[str, Any] = {
        name: ([] if name in {"line_items", "container_numbers"} else blank)
        for name in json_schema(PAGE_SCHEMAS[PO])["properties"]
    }
    answer["shipper"] = {
        "name": {"value": "Acme Ltd", "excerpt": "Acme Ltd"},
        "address": {"value": "1 Dock Road, Hamburg", "excerpt": "1 Dock Road\nHamburg"},
    }
    answer["consignee"] = {"name": blank, "address": blank}
    paths = {f.field_path for f in flatten(PAGE_SCHEMAS[PO].model_validate(answer))}
    assert {"shipper.name", "shipper.address", "consignee.name"} <= paths


def test_parties_reconcile_on_the_name_only() -> None:
    invoice = view(
        "a", CI, {"shipper.name": "Glenrock Trading Co., Ltd", "shipper.address": "41 Mill St"}
    )
    order = view("b", PO, {"shipper.name": "GLENROCK TRADING CO LTD."})
    c = compare_pair("shipper", invoice, order, RC)
    assert c is not None and c.status == RecStatus.match


def test_party_name_normalization_is_case_whitespace_and_punctuation_only() -> None:
    same = nz.normalize("party", "  Acme   Trading, Co.  ", CTX).canonical
    assert same == nz.normalize("party", "ACME TRADING CO", CTX).canonical
    # No legal-suffix rewriting: Ltd and Limited stay different.
    assert (
        nz.normalize("party", "Acme Ltd", CTX).canonical
        != nz.normalize("party", "Acme Limited", CTX).canonical
    )


# --- B4: places normalized to port and country; prompt v2 ------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        "Rotterdam, Netherlands",
        "Port Rotterdam, Netherlands",
        "Port of Rotterdam, Netherlands",
        "ROTTERDAM, NETHERLANDS",
        "418 Mill Street Port Rotterdam, Netherlands",
        "14 Harbour Road Port Rotterdam, Netherlands\nRotterdam 87584",
    ],
)
def test_places_normalize_to_port_and_country(raw: str) -> None:
    assert nz.normalize("place", raw, CTX).canonical == "rotterdam netherlands"


def test_place_without_port_and_country_is_left_as_written() -> None:
    assert nz.normalize("place", "Singapore", CTX).canonical == "singapore"
    assert nz.normalize("place", "Port Klang", CTX).canonical == "klang"


def test_prompt_v2_states_destination_and_party_split() -> None:
    from cargomind.pipeline.prompts import extraction_image_v2, extraction_v2

    text_system = extraction_v2.build_messages(BL, 1, 1, "page text", "n0nce0123456789abcdef")[0][
        "content"
    ]
    image_system = extraction_image_v2.build_messages(BL, 1, 1)[0]["content"]
    assert extraction_v2.PROMPT_VERSION == "extract-v2"
    assert extraction_image_v2.PROMPT_VERSION == "extract-image-v2"
    for system in (text_system, image_system):
        assert "port of discharge" in system and '"name"' in system and '"address"' in system


# --- B5: Missing value explanation text --------------------------------------------------


def test_missing_value_explanation_reads_correctly() -> None:
    c = compare_pair(
        "consignee", view("a", CI, {"consignee.name": "Acme Ltd"}), view("b", BL, {}), RC
    )
    assert c is not None
    assert "on the document on document" not in c.explanation
    assert c.explanation == (
        "consignee is on document a but not on document b, where it is required"
    )


# --- B8: excerpt verification tolerates spacing between digits and units ---------------


def test_excerpt_matches_when_only_digit_unit_spacing_differs() -> None:
    check = provenance.check_excerpt("17,475.8 kg", "Net Wt 17,475.8 kg", "Net Wt 17,475.8kg\n")
    assert check.excerpt_verified and not check.uncertain
    assert check.match_type == "normalized_spacing"


def test_spacing_match_never_joins_digit_groups() -> None:
    # "1 234" and "1234" are different numbers; spaces between digits are kept.
    check = provenance.check_excerpt("1 234", "Total 1 234", "Total 1234")
    assert not check.excerpt_verified and check.uncertain


# --- B2: provider 5xx/timeouts pause the job instead of failing the document ----------


def _server_errors_then(ok_after: int, fake: Any) -> Any:
    count = {"n": 0}

    def responder(request: ChatRequest) -> ChatResult:
        if request.schema_name != "document_classification":
            count["n"] += 1
            if count["n"] <= ok_after:
                raise ServerError("HTTP 503", http_status=503)
        result: ChatResult = fake(request)
        return result

    return responder


@pytest.mark.api
def test_server_errors_pause_the_job_and_do_not_fail_the_document(e2e: Any) -> None:
    from tests.conftest import create_shipment, upload, wait_for
    from tests.helpers.fake_model import HonestFake
    from tests.helpers.files import make_text_pdf
    from tests.test_pipeline_e2e import packing_pages

    # More 5xx than the old page budget (3 attempts) and document budget allowed.
    client, _ = e2e(
        _server_errors_then(12, HonestFake()),
        model_max_rate_limit_retries=1,
        model_breaker_window=100,  # keep the breaker closed: test the gateway path alone
        model_backoff_base_seconds=0.001,
        model_backoff_cap_seconds=0.001,
        model_unavailable_retry_seconds=0.01,
    )
    sid = create_shipment(client)
    doc = upload(client, sid, make_text_pdf(packing_pages()), "p.pdf").json()["id"]
    wait_for(
        lambda: client.get(f"/api/v1/documents/{doc}").json()["status"] == "processed",
        timeout=30,
    )
    exceptions = client.get(f"/api/v1/shipments/{sid}/exceptions").json()
    assert not [e for e in exceptions if e["source_type"] == "page_extraction_failure"]
    jobs = client.get("/api/v1/jobs?limit=10").json()
    assert all(j["status"] == "succeeded" for j in jobs)


@pytest.mark.api
def test_gateway_pauses_with_model_unavailable_after_transient_retries(gateway_env: Any) -> None:
    from cargomind.adapters.model.fake import FakeModelAdapter
    from cargomind.services.model_gateway import MODEL_UNAVAILABLE, PauseJob
    from tests.test_adapters_gateway import CTX as GW_CTX
    from tests.test_adapters_gateway import _request

    def always_503(r: ChatRequest) -> ChatResult:
        raise ServerError("HTTP 503", http_status=503)

    gw, _, _ = gateway_env(FakeModelAdapter(always_503), model_breaker_window=100)
    with pytest.raises(PauseJob) as info:
        gw.chat(_request(), GW_CTX)
    assert info.value.reason == MODEL_UNAVAILABLE and info.value.resume_at is not None


def test_honest_fake_answers_split_parties() -> None:
    from tests.helpers.fake_model import honest_answer

    answer = honest_answer(json_schema(PAGE_SCHEMAS[CI]), "Shipper: Acme Ltd\nConsignee: B Co")
    assert answer["shipper"]["name"]["value"] == "Acme Ltd"
    assert json.dumps(answer)  # serialisable
