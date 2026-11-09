"""PDF validation, run inside the sandbox child process (ADR 0016, spec AC-04/06/08).

Counts pages, rejects encrypted files, and decompresses each page's content
streams while totalling the output against the decompression limit. It returns
metadata only; no text is returned or logged.
"""

from __future__ import annotations

from typing import Any


def probe_pdf(payload: dict[str, Any]) -> dict[str, Any]:
    from pypdf import PdfReader, overwrite_configuration

    path = str(payload["path"])
    limit = int(payload["decompression_limit_bytes"])
    max_pages = int(payload["max_pages"])
    # pypdf's own per-stream caps (pypdf >= 7 Configuration API), set to our limit.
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
        reader = PdfReader(path, strict=False)
        if reader.is_encrypted:
            return {"status": "encrypted"}
        page_count = len(reader.pages)
        if page_count == 0:
            return {"status": "malformed", "error": "no_pages"}
        if page_count > max_pages:
            return {"status": "too_many_pages", "pages": page_count}
        total = 0
        for page in reader.pages:
            contents = page.get_contents()
            if contents is None:
                continue
            total += len(contents.get_data())
            if total > limit:
                return {"status": "decompression_limit", "pages": page_count}
    except Exception as exc:  # noqa: BLE001 - any parse failure means unreadable
        name = type(exc).__name__
        if "Limit" in name:  # pypdf.errors.LimitReachedError and similar
            return {"status": "decompression_limit"}
        return {"status": "malformed", "error": name}
    return {"status": "ok", "pages": page_count, "decompressed_bytes": total}
