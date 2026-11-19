"""Arm B (deterministic baseline) on dev bundles only; no model is called."""

from __future__ import annotations

from pathlib import Path

import pytest

from cargomind.adapters.text.tesseract import TesseractOcr
from cargomind.pipeline.types import DocType
from eval import baseline, oracle
from eval.pagetext import PageText
from eval.workspace import Workspace, offline_settings
from tests.helpers.datasets import bundle_folders

pytestmark = pytest.mark.unit


def test_extracts_f1_kv_and_f2_two_column_text() -> None:
    kv = "COMMERCIAL INVOICE\nInvoice No.: INV-2026-1\nGross Weight: 1,234.5 kg\n"
    got = {v.field_path: v.value for v in baseline.extract_page(DocType.commercial_invoice, kv)}
    assert got == {"invoice_number": "INV-2026-1", "gross_weight": "1,234.5 kg"}
    two = "Exporter Invoice Number INV-2026-2\nAcme Trading Ltd Order Reference PO-12345\n"
    got = {v.field_path: v.value for v in baseline.extract_page(DocType.commercial_invoice, two)}
    assert got == {
        "invoice_number": "INV-2026-2",
        "po_number": "PO-12345",
        "shipper.name": "Acme Trading Ltd",  # baseline-v2: party name (schema-v2 split)
    }


def test_table_rows_parsed_from_the_right() -> None:
    text = (
        "No. Description Qty Unit Price Amount\n"
        "1 Ball bearing 6204 108 180.31 19,473.48\n"
        "2 Copper wire 2.5 mm2 1,189 pcs 84.40 100,351.60\n"
        "Total Quantity: 1,297 pcs\n"
    )
    got = {v.field_path: v.value for v in baseline.extract_page(DocType.commercial_invoice, text)}
    assert got["line_items[0].description"] == "Ball bearing 6204"
    assert got["line_items[0].quantity"] == "108"
    assert got["line_items[1].quantity"] == "1,189 pcs"
    assert got["line_items[1].line_total"] == "100,351.60"
    assert got["total_quantity"] == "1,297 pcs"


def test_excerpt_is_a_verbatim_line_of_the_page() -> None:
    text = "PACKING LIST\nNet Weight: 900.0 kg\n"
    for v in baseline.extract_page(DocType.packing_list, text):
        assert v.excerpt is not None and v.value is not None
        assert v.excerpt in text and v.value in v.excerpt


def test_rule_count_is_recorded() -> None:
    assert baseline.rule_count() == 92  # docs/evaluation/baseline-effort.md


@pytest.mark.slow
@pytest.mark.skipif(not TesseractOcr().available(), reason="Tesseract not installed")
def test_text_layer_dev_bundles_are_perfect_and_scans_run(tmp_path: Path) -> None:
    ws = Workspace(offline_settings(tmp_path))
    pt = PageText(ws, cache=tmp_path / "cache")
    for folder in bundle_folders(oracle.DATASETS / "dev"):
        truth = oracle.load_truth(folder)
        scored = ws.score_values(
            truth["bundle_id"], baseline.bundle_inputs(folder, truth, pt), baseline.BASELINE_PROV
        )
        if not any(d["scanned"] for d in truth["documents"]):
            assert scored.predicted == oracle.truth_keys(truth), truth["bundle_id"]
