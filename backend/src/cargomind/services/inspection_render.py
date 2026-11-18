"""Sandbox-side helpers for Document Inspection (read-only; spec AC-91, AC-92).

Called through `run_sandboxed("cargomind.services.inspection_render:<fn>", ...)`, so the
parse timeout and memory cap apply to untrusted files, exactly as for page rendering.
They return plain data only (sizes, characters with boxes); nothing is written.
No pipeline or evaluation code imports this module.
"""

from __future__ import annotations

from typing import Any


def page_sizes(payload: dict[str, Any]) -> dict[str, Any]:
    """Each page's size: PDF pages in points, image uploads in pixels."""
    kind = str(payload["kind"])
    try:
        if kind == "pdf":
            import pypdfium2 as pdfium

            pdf = pdfium.PdfDocument(str(payload["path"]))
            try:
                sizes = [list(pdf[i].get_size()) for i in range(len(pdf))]
            finally:
                pdf.close()
        else:
            from PIL import Image

            Image.MAX_IMAGE_PIXELS = int(payload["max_pixels"])
            with Image.open(str(payload["path"])) as image:
                sizes = [[float(image.width), float(image.height)]]
    except Exception as exc:  # noqa: BLE001 - unreadable input
        return {"status": "unreadable", "error": type(exc).__name__}
    return {"status": "ok", "sizes": sizes}


def pdf_glyphs(payload: dict[str, Any]) -> dict[str, Any]:
    """The text layer of one PDF page: each character with its box as page fractions
    (top-left origin). Whitespace and characters without a box are left out."""
    import pypdfium2 as pdfium

    index = int(payload["page_index"])
    try:
        pdf = pdfium.PdfDocument(str(payload["path"]))
    except Exception as exc:  # noqa: BLE001 - unreadable input
        return {"status": "unreadable", "error": type(exc).__name__}
    try:
        if index < 0 or index >= len(pdf):
            return {"status": "no_such_page"}
        page = pdf[index]
        width, height = page.get_size()
        text = page.get_textpage()
        try:
            glyphs = []
            for i in range(text.count_chars()):
                ch = text.get_text_range(i, 1)
                if not ch or ch.isspace():
                    continue
                left, bottom, right, top = text.get_charbox(i)
                if right <= left or top <= bottom:
                    continue
                glyphs.append(
                    [
                        ch,
                        left / width,
                        1 - top / height,
                        right / width,
                        1 - bottom / height,
                    ]
                )
        finally:
            text.close()
        return {"status": "ok", "glyphs": glyphs}
    finally:
        pdf.close()
