"""File type detection from magic bytes only (spec AC-01, AC-02)."""

from __future__ import annotations

from cargomind.db.enums import DetectedFileType

PDF_MAGIC = b"%PDF-"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"

HEAD_BYTES = 16


def detect_file_type(head: bytes) -> DetectedFileType | None:
    """Return the type indicated by the first bytes, or None if not allowed."""
    if head.startswith(PDF_MAGIC):
        return DetectedFileType.pdf
    if head.startswith(PNG_MAGIC):
        return DetectedFileType.png
    if head.startswith(JPEG_MAGIC):
        return DetectedFileType.jpeg
    return None
