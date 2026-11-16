"""PDF probe outcomes and sandbox enforcement (spec AC-04, AC-06, AC-08; ADR 0016).

The memory-cap tests record what is actually enforced on this machine: on macOS
`setrlimit(RLIMIT_AS)` fails, so the cap relies on the child watchdog and the
parent's RSS polling (see docs/runbook.md, "Known limitations").
"""

from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from cargomind.adapters.uploads.pdf_probe import probe_pdf
from cargomind.adapters.uploads.sandbox import run_sandboxed
from tests.helpers.files import make_flate_bomb_pdf, make_pdf, malformed_pdf

TESTS_ROOT = str(Path(__file__).resolve().parents[1])
TARGETS = "tests.helpers.sandbox_targets"


def _probe(tmp_path: Path, content: bytes, max_pages: int = 5, limit: int = 2_000_000) -> Any:
    path = tmp_path / "f.pdf"
    path.write_bytes(content)
    return probe_pdf(
        {"path": str(path), "max_pages": max_pages, "decompression_limit_bytes": limit}
    )


@pytest.mark.unit
class TestProbe:
    def test_valid_pdf_counts_pages(self, tmp_path: Path) -> None:
        assert _probe(tmp_path, make_pdf(3)) == {
            "status": "ok",
            "pages": 3,
            "decompressed_bytes": pytest.approx(156, abs=60),
        }

    def test_page_limit(self, tmp_path: Path) -> None:  # AC-04
        assert _probe(tmp_path, make_pdf(6), max_pages=5)["status"] == "too_many_pages"

    def test_encrypted(self, tmp_path: Path) -> None:  # AC-08
        assert _probe(tmp_path, make_pdf(1, encrypt_password="pw"))["status"] == "encrypted"

    def test_malformed(self, tmp_path: Path) -> None:  # AC-08
        assert _probe(tmp_path, malformed_pdf())["status"] == "malformed"

    def test_decompression_limit(self, tmp_path: Path) -> None:  # AC-06
        bomb = make_flate_bomb_pdf(5_000_000)
        assert len(bomb) < 20_000
        assert _probe(tmp_path, bomb, limit=2_000_000)["status"] == "decompression_limit"

    def test_under_decompression_limit(self, tmp_path: Path) -> None:
        assert _probe(tmp_path, make_flate_bomb_pdf(1_000_000))["status"] == "ok"


@pytest.mark.slow
class TestSandbox:
    def test_ok_roundtrip_and_rlimit_report(self) -> None:
        result = run_sandboxed(
            f"{TARGETS}:echo",
            {"value": 7},
            timeout_seconds=10,
            memory_mb=256,
            extra_pythonpath=[TESTS_ROOT],
        )
        assert result.status == "ok" and result.result == {"echo": 7}
        if sys.platform == "darwin":
            # Documented limitation: macOS does not accept RLIMIT_AS here.
            assert result.extra["rlimit_applied"] is False

    def test_timeout_kills_child(self) -> None:  # AC-06
        started = time.monotonic()
        result = run_sandboxed(
            f"{TARGETS}:sleep",
            {"seconds": 30},
            timeout_seconds=1,
            memory_mb=256,
            extra_pythonpath=[TESTS_ROOT],
        )
        assert result.status == "timeout" and result.killed_by == "timeout"
        assert result.returncode is not None and result.returncode < 0
        assert time.monotonic() - started < 5

    def test_gradual_allocation_stopped_near_cap(self) -> None:  # AC-06 memory cap
        result = run_sandboxed(
            f"{TARGETS}:allocate",
            {"chunks": 40, "chunk_mb": 25, "pause": 0.02},
            timeout_seconds=30,
            memory_mb=256,
            extra_pythonpath=[TESTS_ROOT],
        )
        assert result.status == "memory_exceeded"
        assert result.killed_by in {"child_watchdog", "parent_memory_watch"}

    def test_single_large_allocation_killed(self) -> None:  # AC-06 memory cap
        result = run_sandboxed(
            f"{TARGETS}:allocate",
            {"chunks": 1, "chunk_mb": 1500},
            timeout_seconds=30,
            memory_mb=256,
            extra_pythonpath=[TESTS_ROOT],
        )
        assert result.status == "memory_exceeded"


@pytest.mark.slow
@pytest.mark.skipif(
    sys.platform != "linux",
    reason="RLIMIT_AS cannot be lowered on macOS (setrlimit raises ValueError); the cap there "
    "relies on the watchdog and parent RSS polling (docs/runbook.md, Known limitations)",
)
def test_rlimit_as_hard_limit_applied_on_linux() -> None:  # ADR 0016
    memory_mb = 256
    result = run_sandboxed(
        f"{TARGETS}:report_rlimit",
        {},
        timeout_seconds=10,
        memory_mb=memory_mb,
        extra_pythonpath=[TESTS_ROOT],
    )
    assert result.status == "ok"
    assert result.extra["rlimit_applied"] is True
    assert result.result is not None
    assert result.result["hard"] == memory_mb * 1024 * 1024
    assert result.result["soft"] == memory_mb * 1024 * 1024


@pytest.mark.slow
def test_large_output_is_drained_not_deadlocked() -> None:
    # Regression: output larger than the pipe buffer used to block the child until timeout.
    result = run_sandboxed(
        f"{TARGETS}:large_output",
        {"size": 3_000_000},
        timeout_seconds=15,
        memory_mb=512,
        extra_pythonpath=[TESTS_ROOT],
    )
    assert result.status == "ok"
    assert result.result is not None and len(result.result["blob"]) == 3_000_000


# --- run_limited (used for Tesseract) ---

HOG = [
    sys.executable,
    "-c",
    "import time\nb=[]\nfor _ in range(60):\n    b.append(b'x'*25*1024*1024); time.sleep(0.02)",
]
ENV = {"PATH": "/usr/bin:/bin"}


@pytest.mark.slow
def test_run_limited_memory_cap_timeout_and_output() -> None:
    from cargomind.adapters.uploads.sandbox import run_limited

    hog = run_limited(HOG, b"", timeout_seconds=30, memory_mb=128, env=ENV)
    assert hog.status == "memory_exceeded"
    slow = run_limited(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        b"",
        timeout_seconds=1,
        memory_mb=256,
        env=ENV,
    )
    assert slow.status == "timeout"
    big = run_limited(
        [sys.executable, "-c", "import sys; sys.stdout.write('y'*3000000)"],
        b"",
        timeout_seconds=15,
        memory_mb=256,
        env=ENV,
    )
    assert big.status == "ok" and len(big.stdout) == 3_000_000
    echo = run_limited(
        [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read())"],
        b"hello",
        timeout_seconds=15,
        memory_mb=256,
        env=ENV,
    )
    assert (echo.status, echo.stdout, echo.returncode) == ("ok", b"hello", 0)


@pytest.mark.slow
@pytest.mark.skipif(
    shutil.which("tesseract") is None,
    reason="Tesseract binary not found (brew install tesseract / apt install tesseract-ocr)",
)
def test_tesseract_runs_under_memory_cap() -> None:
    from cargomind.adapters.text.tesseract import OcrFailedError, TesseractOcr
    from tests.helpers.files import make_text_image

    image = make_text_image(["PACKING LIST", "Gross Weight: 520.0 kg"])
    assert "PACKING LIST" in TesseractOcr(memory_mb=512).image_to_text(image)
    with pytest.raises(OcrFailedError, match="memory_exceeded"):
        TesseractOcr(memory_mb=1).image_to_text(image)  # far below its working set
