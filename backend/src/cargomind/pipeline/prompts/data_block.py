"""Delimited data block for untrusted document text (ADR 0015, spec AC-51)."""

from __future__ import annotations


class DelimiterCollisionError(ValueError):
    """The random delimiter occurs in the text; the caller must use a new nonce."""


def data_block(text: str, nonce: str) -> str:
    if len(nonce) < 16 or not nonce.isalnum():
        raise ValueError("nonce must be at least 16 alphanumeric characters")
    if nonce in text:
        raise DelimiterCollisionError("delimiter nonce occurs in document text")
    return f'<document_text id="{nonce}">\n{text}\n</document_text id="{nonce}">'
