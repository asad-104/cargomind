"""Tesseract OCR as a separate command-line process (ADR 0026, CLAUDE.md rule 11).

The image goes in on stdin and the text comes out on stdout; nothing is written to
disk or logged. Each page is bounded by a wall-clock timeout and a memory cap enforced
from the parent (RSS polled every 50 ms, same watcher as the parse sandbox). Remaining
limitation: the cap is detected by polling, so a fast allocation can overshoot it
before the process is killed; on macOS no OS-level limit is available (docs/runbook.md).
Tesseract is GPL-licensed tooling invoked as a process only (not linked, imported or
redistributed).
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from typing import Protocol

from cargomind.adapters.uploads.sandbox import run_limited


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
    memory_mb: int = 512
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
        """OCR one page image under the parent-side timeout and memory cap."""
        path = self._path()
        if path is None:
            raise OcrUnavailableError("tesseract not found")
        run = run_limited(
            [path, "stdin", "stdout", "-l", self.language, "--psm", "3"],
            data,
            timeout_seconds=self.timeout_seconds,
            memory_mb=self.memory_mb,
            env={"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "OMP_THREAD_LIMIT": "1"},
        )
        if run.status != "ok":
            raise OcrFailedError(f"tesseract stopped: {run.status}")
        if run.returncode != 0:
            raise OcrFailedError(f"tesseract exited with {run.returncode}")
        return run.stdout.decode("utf-8", "replace")
