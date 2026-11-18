"""Read models for Document Inspection (spec AC-91 to AC-93; ADR 0038). Read-only.

- Page images: server-rendered PNGs at a few fixed widths, for PDFs and image uploads, in
  the same sandbox and limits as thumbnails, kept in a bounded in-memory LRU (never on
  disk), looked up through the document on every request.
- Pages: per page, its text source, size at 100% zoom, whether its extraction failed (the
  page-extraction-failure exception owns its fields) and how many fields cite it.
- Page text: the stored text the pipeline used, for the evidence page-text view.
- Evidence boxes: where a field's VERIFIED excerpt is on its cited page. Text-layer pages
  use the PDF's own character boxes; OCR pages use Tesseract word boxes on the same page
  image the pipeline used. No boxes are returned when the excerpt is not verified, the
  page has no independent text, or the excerpt cannot be located; a box is never invented.
- Field history: the field's review actions.

No pipeline or evaluation code imports this module.
"""

from __future__ import annotations

import base64
import io
import shutil
import threading
from collections import OrderedDict
from dataclasses import asdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from cargomind.adapters.storage.local import LocalStorage
from cargomind.adapters.uploads.sandbox import run_limited, run_sandboxed
from cargomind.config import Settings
from cargomind.db.enums import DetectedFileType, ExceptionSourceType, PageTextSource
from cargomind.db.models import (
    Document,
    DocumentPage,
    ExtractedField,
    ReviewAction,
    ShipmentException,
)
from cargomind.services.errors import AppError, NotFoundError, UnprocessableError
from cargomind.services.evidence_match import Glyph, match_excerpt
from cargomind.services.thumbnails import CACHE_BYTES, Thumbnail, _Lru

#: Widths a page image may be requested at (the UI picks the smallest that is sharp).
PAGE_WIDTHS = (800, 1200, 1600, 2400)
IMAGE_CACHE = _Lru(6 * CACHE_BYTES)
CSS_PX_PER_POINT = 96 / 72


class PageImageUnavailableError(AppError):
    status_code = 422
    code = "page_image_unavailable"


class _Small:
    """A small LRU for derived page data (sizes, glyphs, OCR words)."""

    def __init__(self, size: int) -> None:
        self.size = size
        self.items: OrderedDict[str, Any] = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key: str) -> Any:
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
                return self.items[key]
            return None

    def put(self, key: str, value: Any) -> None:
        with self.lock:
            self.items[key] = value
            self.items.move_to_end(key)
            while len(self.items) > self.size:
                self.items.popitem(last=False)


SIZES = _Small(256)
GLYPHS = _Small(64)


def _document(session: Session, document_id: str) -> Document:
    doc = session.get(Document, document_id)
    if doc is None:
        raise NotFoundError("Document not found")
    return doc


def _page_count(doc: Document) -> int:
    return doc.page_count or 1


def _check_page(doc: Document, page: int) -> None:
    if page < 1 or page > _page_count(doc):
        raise NotFoundError("Page not found", code="page_not_found")


def _kind(doc: Document) -> str:
    return "pdf" if doc.detected_type == DetectedFileType.pdf else "image"


def _sandbox(fn: str, payload: dict[str, Any], settings: Settings) -> dict[str, Any] | None:
    outcome = run_sandboxed(
        f"cargomind.services.inspection_render:{fn}",
        payload,
        timeout_seconds=settings.pdf_parse_timeout_seconds,
        memory_mb=settings.pdf_parse_memory_mb,
    )
    result = outcome.result or {}
    if outcome.status != "ok" or result.get("status") != "ok":
        return None
    return result


# --- page images -------------------------------------------------------------------------


def page_image(
    session: Session,
    storage: LocalStorage,
    settings: Settings,
    document_id: str,
    page: int,
    width: int,
) -> Thumbnail:
    if width not in PAGE_WIDTHS:
        raise UnprocessableError(
            f"width must be one of {', '.join(map(str, PAGE_WIDTHS))}", code="invalid_width"
        )
    doc = _document(session, document_id)
    _check_page(doc, page)
    key = f"{doc.sha256}:{page}:{width}"
    cached = IMAGE_CACHE.get(key)
    if cached is not None:
        return cached
    path = storage.path_for(doc.stored_name)
    if not path.exists():
        raise NotFoundError("Document file not found", code="file_missing")
    outcome = run_sandboxed(
        "cargomind.services.thumbnail_render:render_thumbnail",
        {
            "path": str(path),
            "kind": _kind(doc),
            "page_index": page - 1,
            "width": width,
            "max_pixels": max(settings.max_image_pixels, settings.render_max_pixels),
        },
        timeout_seconds=settings.pdf_parse_timeout_seconds,
        memory_mb=settings.pdf_parse_memory_mb,
    )
    result = outcome.result or {}
    if outcome.status != "ok" or result.get("status") != "ok":
        raise PageImageUnavailableError("The page could not be rendered")
    image = Thumbnail(base64.b64decode(str(result["png_b64"])), f'"{key}"')
    IMAGE_CACHE.put(key, image)
    return image


# --- pages -----------------------------------------------------------------------------------


def _sizes(doc: Document, storage: LocalStorage, settings: Settings) -> list[list[float]] | None:
    cached = SIZES.get(doc.sha256)
    if cached is not None:
        return list(cached)
    path = storage.path_for(doc.stored_name)
    if not path.exists():
        return None
    result = _sandbox(
        "page_sizes",
        {"path": str(path), "kind": _kind(doc), "max_pixels": settings.max_image_pixels},
        settings,
    )
    if result is None:
        return None
    sizes = [[float(w), float(h)] for w, h in result["sizes"]]
    SIZES.put(doc.sha256, sizes)
    return sizes


def _failures(session: Session, doc: Document) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    prefix = f"{doc.id}:p"
    for exc in session.scalars(
        select(ShipmentException).where(
            ShipmentException.document_id == doc.id,
            ShipmentException.source_type == ExceptionSourceType.page_extraction_failure,
        )
    ):
        tail = exc.source_id[len(prefix) :] if exc.source_id.startswith(prefix) else ""
        if tail.isdigit():
            out[int(tail)] = {
                "exception_id": exc.id,
                "status": exc.status.value,
                "explanation": exc.explanation,
            }
    return out


def document_pages(
    session: Session, storage: LocalStorage, settings: Settings, document_id: str
) -> dict[str, Any]:
    doc = _document(session, document_id)
    sources = {
        p.page_number: p
        for p in session.scalars(select(DocumentPage).where(DocumentPage.document_id == doc.id))
    }
    counts = dict(
        session.execute(
            select(ExtractedField.page_number, func.count())
            .where(ExtractedField.document_id == doc.id, ExtractedField.raw_value.is_not(None))
            .group_by(ExtractedField.page_number)
        ).all()
    )
    failures = _failures(session, doc)
    sizes = _sizes(doc, storage, settings)
    scale = CSS_PX_PER_POINT if _kind(doc) == "pdf" else 1.0
    pages = []
    for n in range(1, _page_count(doc) + 1):
        stored = sources.get(n)
        size = sizes[n - 1] if sizes and n - 1 < len(sizes) else None
        pages.append(
            {
                "page": n,
                "source": stored.source.value if stored else None,
                "has_text": bool(stored and stored.text.strip()),
                "width": round(size[0] * scale, 1) if size else None,
                "height": round(size[1] * scale, 1) if size else None,
                "fields": int(counts.get(n, 0)),
                "failure": failures.get(n),
            }
        )
    return {"document_id": doc.id, "page_count": _page_count(doc), "pages": pages}


def page_text(session: Session, document_id: str, page: int) -> dict[str, Any]:
    doc = _document(session, document_id)
    _check_page(doc, page)
    stored = session.scalar(
        select(DocumentPage).where(
            DocumentPage.document_id == doc.id, DocumentPage.page_number == page
        )
    )
    return {
        "document_id": doc.id,
        "page": page,
        "source": stored.source.value if stored else None,
        "text": stored.text if stored else None,
    }


# --- evidence boxes ----------------------------------------------------------------------


def _text_layer_glyphs(
    doc: Document, page: int, storage: LocalStorage, settings: Settings
) -> list[Glyph] | None:
    key = f"text:{doc.sha256}:{page}"
    cached = GLYPHS.get(key)
    if cached is not None:
        return list(cached)
    result = _sandbox(
        "pdf_glyphs",
        {"path": str(storage.path_for(doc.stored_name)), "page_index": page - 1},
        settings,
    )
    if result is None:
        return None
    glyphs = [Glyph(str(g[0]), *map(float, g[1:])) for g in result["glyphs"]]
    GLYPHS.put(key, glyphs)
    return glyphs


def _page_png(doc: Document, page: int, storage: LocalStorage, settings: Settings) -> bytes | None:
    """The page image the pipeline used: image uploads as stored; PDF pages rendered at
    the pipeline's DPI (the same sandboxed renderer)."""
    path = storage.path_for(doc.stored_name)
    if _kind(doc) == "image":
        return path.read_bytes()
    outcome = run_sandboxed(
        "cargomind.adapters.text.render:render_page",
        {
            "path": str(path),
            "page_index": page - 1,
            "dpi": settings.render_dpi,
            "max_pixels": settings.render_max_pixels,
        },
        timeout_seconds=settings.pdf_parse_timeout_seconds,
        memory_mb=settings.pdf_parse_memory_mb,
    )
    result = outcome.result or {}
    if outcome.status != "ok" or result.get("status") != "ok":
        return None
    return base64.b64decode(str(result["png_b64"]))


def parse_tsv(tsv: str, width: int, height: int) -> list[Glyph]:
    """Tesseract TSV → word glyphs as page fractions (level 5 rows with text)."""
    words: list[Glyph] = []
    for line in tsv.splitlines()[1:]:
        cols = line.split("\t")
        if len(cols) < 12 or cols[0] != "5" or not cols[11].strip():
            continue
        left, top, w, h = (int(c) for c in cols[6:10])
        words.append(
            Glyph(cols[11], left / width, top / height, (left + w) / width, (top + h) / height)
        )
    return words


def _ocr_glyphs(
    doc: Document, page: int, storage: LocalStorage, settings: Settings
) -> list[Glyph] | None:
    key = f"ocr:{doc.sha256}:{page}"
    cached = GLYPHS.get(key)
    if cached is not None:
        return list(cached)
    tesseract = shutil.which("tesseract")
    data = _page_png(doc, page, storage, settings)
    if tesseract is None or data is None:
        return None
    from PIL import Image

    with Image.open(io.BytesIO(data)) as probe:
        width, height = probe.size
    run = run_limited(
        [tesseract, "stdin", "stdout", "-l", "eng", "--psm", "3", "tsv"],
        data,
        timeout_seconds=settings.tesseract_timeout_seconds,
        memory_mb=settings.tesseract_memory_mb,
        env={"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "OMP_THREAD_LIMIT": "1"},
    )
    if run.status != "ok" or run.returncode != 0:
        return None
    glyphs = parse_tsv(run.stdout.decode("utf-8", "replace"), width, height)
    GLYPHS.put(key, glyphs)
    return glyphs


def field_evidence(
    session: Session, storage: LocalStorage, settings: Settings, field_id: str
) -> dict[str, Any]:
    field = session.get(ExtractedField, field_id)
    if field is None:
        raise NotFoundError("Field not found")
    doc = _document(session, field.document_id)
    stored = session.scalar(
        select(DocumentPage).where(
            DocumentPage.document_id == doc.id, DocumentPage.page_number == field.page_number
        )
    )
    source = stored.source if stored else None
    out: dict[str, Any] = {
        "field_id": field.id,
        "document_id": doc.id,
        "page": field.page_number,
        "page_source": source.value if source else None,
        "excerpt": field.source_excerpt,
        "excerpt_verified": field.excerpt_verified,
        "match_type": field.excerpt_match_type,
        "method": None,
        "occurrences": [],
        "reason": None,
    }
    if not field.source_excerpt:
        out["reason"] = "no_excerpt"
        return out
    if not field.excerpt_verified:
        out["reason"] = "excerpt_not_verified"
        return out
    if source == PageTextSource.text_layer and _kind(doc) == "pdf":
        out["method"] = "text_layer"
        glyphs = _text_layer_glyphs(doc, field.page_number, storage, settings)
    elif source == PageTextSource.ocr:
        out["method"] = "ocr_words"
        glyphs = _ocr_glyphs(doc, field.page_number, storage, settings)
        if glyphs is None:
            out["reason"] = "ocr_unavailable"
            return out
    else:
        out["reason"] = "no_page_text"
        return out
    if glyphs is None:
        out["reason"] = "positions_unavailable"
        return out
    found = match_excerpt(glyphs, field.source_excerpt)
    out["occurrences"] = [[asdict(b) for b in boxes] for boxes in found]
    if not found:
        out["reason"] = "not_located"
    return out


# --- review history ------------------------------------------------------------------------


def field_history(session: Session, field_id: str) -> list[dict[str, Any]]:
    if session.get(ExtractedField, field_id) is None:
        raise NotFoundError("Field not found")
    rows = session.scalars(
        select(ReviewAction)
        .where(ReviewAction.target_type == "field", ReviewAction.target_id == field_id)
        .order_by(ReviewAction.created_at, ReviewAction.id)
    )
    return [
        {
            "id": r.id,
            "action": r.action_type.value,
            "reviewer": r.reviewer,
            "note": r.note,
            "before_value": r.before_value,
            "after_value": r.after_value,
            "created_at": r.created_at,
        }
        for r in rows
    ]
