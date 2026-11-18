"""Render a small page thumbnail, inside the sandbox child (ADR 0016, 0033).

Called through `run_sandboxed("cargomind.services.thumbnail_render:render_thumbnail", ...)`,
so the parse timeout and memory cap apply to untrusted input, exactly as for page rendering.
PDF pages are rendered with pypdfium2 at the scale that gives the target width; PNG and
JPEG uploads are decoded with Pillow under the upload pixel limit and scaled down. Returns
metadata and base64 PNG bytes only.
"""

from __future__ import annotations

import base64
import io
from typing import Any


def render_thumbnail(payload: dict[str, Any]) -> dict[str, Any]:
    from PIL import Image

    width = int(payload["width"])
    index = int(payload["page_index"])
    kind = str(payload["kind"])
    Image.MAX_IMAGE_PIXELS = int(payload["max_pixels"])
    try:
        if kind == "pdf":
            import pypdfium2 as pdfium

            pdf = pdfium.PdfDocument(str(payload["path"]))
            try:
                if index < 0 or index >= len(pdf):
                    return {"status": "no_such_page"}
                page = pdf[index]
                page_width, _ = page.get_size()
                image = page.render(scale=width / page_width).to_pil().convert("RGB")
            finally:
                pdf.close()
        else:
            if index != 0:
                return {"status": "no_such_page"}
            with Image.open(str(payload["path"])) as source:
                source.draft("RGB", (width, width * 4))  # JPEG: decode at reduced size
                image = source.convert("RGB")
                image.thumbnail((width, width * 4))
    except Exception as exc:  # noqa: BLE001 - unreadable input
        return {"status": "unreadable", "error": type(exc).__name__}
    if image.width > width:
        height = max(1, round(image.height * width / image.width))
        image = image.resize((width, height))
    buf = io.BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return {
        "status": "ok",
        "png_b64": base64.b64encode(buf.getvalue()).decode("ascii"),
        "width": image.width,
        "height": image.height,
    }
