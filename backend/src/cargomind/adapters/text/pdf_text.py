"""Per-page PDF text-layer extraction, run inside the sandbox child (ADR 0007, 0016).

Same resource limits as the upload probe. Returns page texts in page order;
nothing is logged. Pages with too little text are flagged for OCR by the caller.
"""

from __future__ import annotations

from typing import Any


def extract_pages(payload: dict[str, Any]) -> dict[str, Any]:
    from pypdf import PdfReader, overwrite_configuration

    limit = int(payload["decompression_limit_bytes"])
    overwrite_configuration(
        maximum_declared_stream_length=limit,
        array_based_stream_maximum_output_length=limit,
        zlib_maximum_output_length=limit,
        lzw_maximum_output_length=limit,
        run_length_maximum_output_length=limit,
        brotli_maximum_output_length=limit,
        jbig2_maximum_output_length=limit,
        image_maximum_buffer_size=limit,
    )
    try:
        reader = PdfReader(str(payload["path"]), strict=False)
        if reader.is_encrypted:
            return {"status": "encrypted"}
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:  # noqa: BLE001 - any parse failure means unreadable
        name = type(exc).__name__
        return {"status": "decompression_limit" if "Limit" in name else "malformed", "error": name}
    return {"status": "ok", "pages": pages}
