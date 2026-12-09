"""Read-only Document Inspection endpoints (AC-91 to AC-93): page images and sizes, pages
with failures, page text, evidence boxes (text layer and OCR words), field history."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from cargomind.services.evidence_match import Glyph, match_excerpt
from cargomind.services.inspection import parse_tsv
from tests.conftest import create_shipment, upload
from tests.helpers.files import make_scanned_pdf, make_text_pdf
from tests.test_page_routes import (  # noqa: F401 - fixtures
    PL_LINES,
    TESSERACT,
    _fields,
    _settle,
    app,
    honest,
)

pytestmark = pytest.mark.api


# --- matching (pure) -------------------------------------------------------------------


def _chars(text: str, y: float, x0: float = 0.1, step: float = 0.01) -> list[Glyph]:
    out = []
    for i, ch in enumerate(text):
        if ch != " ":
            out.append(Glyph(ch, x0 + i * step, y, x0 + (i + 1) * step, y + 0.012))
    return out


@pytest.mark.unit
def test_match_finds_the_excerpt_across_lines_case_and_spacing() -> None:
    glyphs = _chars("Gross Weight: 520.0kg", 0.40) + _chars("Net Weight: 480.0 kg", 0.42)
    (one,) = match_excerpt(glyphs, "gross weight: 520.0 KG")
    assert len(one) == 1 and one[0].y == 0.4 and one[0].x == 0.1
    (two,) = match_excerpt(glyphs, "520.0kg\nNet Weight")
    assert len(two) == 2  # one box per line


@pytest.mark.unit
# AC-68
def test_match_never_invents_a_box() -> None:
    glyphs = _chars("Gross Weight: 520.0 kg", 0.4)
    assert match_excerpt(glyphs, "Gross Weight: 521.0 kg") == []
    assert match_excerpt(glyphs, "   ") == []
    assert match_excerpt([], "anything") == []


@pytest.mark.unit
def test_match_returns_every_occurrence() -> None:
    glyphs = _chars("PCS 10 PCS", 0.2)
    assert len(match_excerpt(glyphs, "PCS")) == 2


@pytest.mark.unit
def test_parse_tsv_reads_word_boxes_as_fractions() -> None:
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight"
        "\tconf\ttext\n"
        "4\t1\t1\t1\t1\t0\t10\t20\t300\t30\t-1\t\n"
        "5\t1\t1\t1\t1\t1\t100\t200\t50\t20\t95\tGross\n"
        "5\t1\t1\t1\t1\t2\t160\t200\t40\t20\t95\t \n"
    )
    (word,) = parse_tsv(tsv, 1000, 2000)
    assert word == Glyph("Gross", 0.1, 0.1, 0.15, 0.11)


# --- endpoints -----------------------------------------------------------------------------


def _processed_text_doc(app: Any) -> tuple[Any, str]:
    client, _ = app(honest())
    sid = create_shipment(client)
    doc_id = upload(client, sid, make_text_pdf([PL_LINES, ["Page two", "Notes: none"]]), "pl.pdf")
    doc_id = doc_id.json()["id"]
    _settle(client, sid)
    return client, doc_id


def test_pages_report_source_size_and_field_counts(app: Any) -> None:
    client, doc_id = _processed_text_doc(app)
    out = client.get(f"/api/v1/documents/{doc_id}/pages").json()
    assert out["page_count"] == 2
    first = out["pages"][0]
    assert first["source"] == "text_layer" and first["has_text"]
    assert (first["width"], first["height"]) == (816.0, 1056.0)  # US letter at 96/72
    assert first["fields"] > 0 and first["failure"] is None
    text = client.get(f"/api/v1/documents/{doc_id}/pages/1/text").json()
    assert text["source"] == "text_layer" and "Gross Weight" in text["text"]


def test_page_image_widths_cache_and_errors(app: Any) -> None:
    client, doc_id = _processed_text_doc(app)
    res = client.get(f"/api/v1/documents/{doc_id}/pages/1/image?width=800")
    assert res.status_code == 200 and res.headers["content-type"] == "image/png"
    import io

    from PIL import Image

    assert Image.open(io.BytesIO(res.content)).width == 800
    again = client.get(
        f"/api/v1/documents/{doc_id}/pages/1/image?width=800",
        headers={"If-None-Match": res.headers["etag"]},
    )
    assert again.status_code == 304
    assert client.get(f"/api/v1/documents/{doc_id}/pages/1/image?width=777").status_code == 422
    assert client.get(f"/api/v1/documents/{doc_id}/pages/9/image").status_code == 404
    assert client.post(f"/api/v1/documents/{doc_id}/pages/1/image").status_code == 405


# AC-68
def test_text_layer_evidence_boxes_land_on_the_excerpt(app: Any, db_session: Session) -> None:
    client, doc_id = _processed_text_doc(app)
    gross = _fields(db_session, doc_id)["gross_weight"]
    assert gross.excerpt_verified
    ev = client.get(f"/api/v1/fields/{gross.id}/evidence").json()
    assert ev["method"] == "text_layer" and ev["reason"] is None
    ((box,),) = ev["occurrences"]
    # make_text_pdf: 10 pt Helvetica lines from y=750 pt, 14 pt apart, x=50 pt on 612x792.
    line = PL_LINES.index(next(x for x in PL_LINES if x.startswith("Gross Weight")))
    baseline = 750 - 14 * line
    assert abs(box["x"] - 50 / 612) < 0.01
    assert (1 - baseline / 792) - 0.02 < box["y"] < (1 - baseline / 792) + 0.005
    assert 0 < box["w"] < 0.5 and 0 < box["h"] < 0.03


# AC-68
def test_unverified_excerpt_gets_no_box(app: Any, db_session: Session) -> None:
    client, doc_id = _processed_text_doc(app)
    gross = _fields(db_session, doc_id)["gross_weight"]
    gross.excerpt_verified = False
    db_session.commit()
    ev = client.get(f"/api/v1/fields/{gross.id}/evidence").json()
    assert ev["occurrences"] == [] and ev["reason"] == "excerpt_not_verified"


def test_field_history_lists_review_actions(app: Any, db_session: Session) -> None:
    client, doc_id = _processed_text_doc(app)
    gross = _fields(db_session, doc_id)["gross_weight"]
    assert client.get(f"/api/v1/fields/{gross.id}/history").json() == []
    ok = client.post(
        f"/api/v1/fields/{gross.id}/review",
        json={"reviewer": "Asad", "action": "correct", "value": "521.0 kg", "note": "scan"},
    )
    assert ok.status_code == 200
    (entry,) = client.get(f"/api/v1/fields/{gross.id}/history").json()
    assert entry["action"] == "correct_field" and entry["reviewer"] == "Asad"
    assert entry["before_value"] == "520.0 kg" and entry["after_value"] == "521.0 kg"
    assert client.get("/api/v1/fields/nope/history").status_code == 404


@pytest.mark.slow
@pytest.mark.skipif(not TESSERACT.available(), reason="Tesseract binary not found")
# AC-68
def test_ocr_page_evidence_uses_tesseract_word_boxes(app: Any, db_session: Session) -> None:
    client, _ = app(honest(), ocr=TESSERACT, page_image_route="tesseract")
    sid = create_shipment(client)
    doc_id = upload(client, sid, make_scanned_pdf([PL_LINES]), "scan.pdf").json()["id"]
    _settle(client, sid)
    gross = _fields(db_session, doc_id)["gross_weight"]
    assert gross.excerpt_verified
    ev = client.get(f"/api/v1/fields/{gross.id}/evidence").json()
    assert ev["method"] == "ocr_words" and ev["page_source"] == "ocr"
    assert ev["occurrences"] and all(0 <= b["y"] <= 1 for b in ev["occurrences"][0])
    pages = client.get(f"/api/v1/documents/{doc_id}/pages").json()["pages"]
    assert pages[0]["source"] == "ocr"
