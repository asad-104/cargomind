"""Render one PDF page to PNG with pypdfium2, inside the sandbox child (ADR 0016, 0026).

Called through `run_sandboxed("cargomind.adapters.text.render:render_page", ...)`, so the
parse timeout and memory cap apply. Returns metadata and base64 PNG bytes only.
"""

from __future__ import annotations

import base64
import io
from typing import Any


def render_page(payload: dict[str, Any]) -> dict[str, Any]:
    import pypdfium2 as pdfium

    index = int(payload["page_index"])
    dpi = int(payload["dpi"])
    max_pixels = int(payload["max_pixels"])
    try:
        pdf = pdfium.PdfDocument(str(payload["path"]))
    except Exception as exc:  # noqa: BLE001 - unreadable input
        return {"status": "unreadable", "error": type(exc).__name__}
    try:
        if index < 0 or index >= len(pdf):
            return {"status": "no_such_page"}
        page = pdf[index]
        width_pt, height_pt = page.get_size()
        scale = dpi / 72.0
        if width_pt * scale * height_pt * scale > max_pixels:
            return {"status": "too_many_pixels"}
        image = page.render(scale=scale).to_pil()
        buf = io.BytesIO()
        image.save(buf, format="PNG", optimize=True)
        return {
            "status": "ok",
            "png_b64": base64.b64encode(buf.getvalue()).decode("ascii"),
            "width": image.width,
            "height": image.height,
        }
    finally:
        pdf.close()
