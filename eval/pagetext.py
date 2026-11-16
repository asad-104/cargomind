"""Page text exactly as the production pipeline reads it (shared by arms A and B).

Text-layer pages come from the sandboxed pypdf extraction; pages below
`min_text_layer_chars` are rendered (pypdfium2, sandboxed) and read with Tesseract. The
production code path is reused (`PipelineHandler._read_pages`), so the baseline sees the
same input as the full workflow. Results are cached locally by file SHA-256 and Tesseract
version (eval/cache/, gitignored); the cache is shared by all arms.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from cargomind.adapters.text.tesseract import TesseractOcr
from cargomind.db.enums import DetectedFileType
from cargomind.services.processing import PipelineHandler, _Doc
from eval.workspace import Workspace

CACHE = Path(__file__).resolve().parent / "cache" / "pagetext"


def _tesseract_version(ocr: TesseractOcr) -> str:
    import subprocess

    try:
        out = subprocess.run(  # noqa: S603 - configured Tesseract command, fixed arguments
            [ocr.command, "--version"], capture_output=True, text=True, check=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return "unavailable"
    return (out.stdout or out.stderr).splitlines()[0].strip()


class PageText:
    def __init__(self, ws: Workspace, cache: Path = CACHE) -> None:
        self.handler = PipelineHandler(ws.container, lambda: None)
        self.cache = cache
        ocr = self.handler.ocr
        self.engine = _tesseract_version(ocr) if isinstance(ocr, TesseractOcr) else "custom"

    def read(self, path: Path) -> list[tuple[str, str]]:
        """[(text, source)] per page; source is text_layer | ocr | unavailable."""
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        key = hashlib.sha256(f"{sha}:{self.engine}".encode()).hexdigest()
        cached = self.cache / f"{key}.json"
        if cached.exists():
            return [(p["text"], p["source"]) for p in json.loads(cached.read_text())]
        doc = _Doc(sha, sha, path, DetectedFileType.pdf)
        # The handler caches page images per job and clears them after each job
        # (PipelineHandler.__call__); do the same per document here.
        self.handler._images = {}
        try:
            pages = self.handler._read_pages(doc)
        finally:
            self.handler._images = {}
        if not isinstance(pages, list):
            raise RuntimeError(f"page text failed: {pages.error_code}")
        out = [(text, source.value) for text, source in pages]
        self.cache.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps([{"text": t, "source": s} for t, s in out]))
        return out
