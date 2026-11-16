"""Tesseract OCR as a separate command-line process (ADR 0026, CLAUDE.md rule 11).

The image goes in on stdin and the text comes out on stdout; nothing is written to
disk or logged. A timeout bounds each page. Tesseract is GPL-licensed tooling invoked
as a process only (not linked, imported or redistributed).
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from typing import Protocol


class OcrUnavailableError(Exception):
    pass


class OcrFailedError(Exception):
    pass


class OcrEngine(Protocol):
    name: str

    def available(self) -> bool: ...

    def version(self) -> str: ...

    def image_to_text(self, data: bytes) -> str: ...


@dataclass
class TesseractOcr:
    command: str = "tesseract"
    language: str = "eng"
    timeout_seconds: float = 60.0
    name: str = "tesseract"

    def _path(self) -> str | None:
        return shutil.which(self.command)

    def available(self) -> bool:
        return self._path() is not None

    def version(self) -> str:
        path = self._path()
        if path is None:
            raise OcrUnavailableError("tesseract not found")
        out = subprocess.run(  # noqa: S603 - fixed argv
            [path, "--version"], capture_output=True, text=True, timeout=10, check=False
        )
        first = (out.stdout or out.stderr).splitlines()
        return first[0].strip() if first else "tesseract (unknown version)"

    def image_to_text(self, data: bytes) -> str:
        path = self._path()
        if path is None:
            raise OcrUnavailableError("tesseract not found")
        try:
            result = subprocess.run(  # noqa: S603 - fixed argv, no shell
                [path, "stdin", "stdout", "-l", self.language, "--psm", "3"],
                input=data,
                capture_output=True,
                timeout=self.timeout_seconds,
                check=False,
                env={"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "OMP_THREAD_LIMIT": "1"},
            )
        except subprocess.TimeoutExpired as exc:
            raise OcrFailedError("tesseract timed out") from exc
        if result.returncode != 0:
            raise OcrFailedError(f"tesseract exited with {result.returncode}")
        return result.stdout.decode("utf-8", "replace")
