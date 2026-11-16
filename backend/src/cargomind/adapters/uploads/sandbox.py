"""Run untrusted-input parsing in a separate, killable subprocess (ADR 0016).

Enforcement, in order of preference:
1. `setrlimit(RLIMIT_AS)` inside the child, where the OS supports it. On macOS
   this call fails, so it is not relied upon.
2. A watchdog thread inside the child that exits when peak RSS exceeds the cap.
3. The parent polls the child's RSS with `/bin/ps` and kills it over the cap,
   and kills it when the timeout elapses.

The child receives a JSON payload on stdin and prints a JSON result on stdout.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any, Literal

import cargomind

MEMORY_EXIT_CODE = 86
_PS = "/bin/ps"
_POLL_SECONDS = 0.05

SandboxStatus = Literal["ok", "timeout", "memory_exceeded", "crashed"]


@dataclass(frozen=True)
class SandboxResult:
    status: SandboxStatus
    result: dict[str, Any] | None = None
    returncode: int | None = None
    peak_rss_bytes: int | None = None
    killed_by: str | None = None
    detail: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _src_dir() -> str:
    return str(Path(cargomind.__file__).resolve().parent.parent)


def _rss_bytes(pid: int) -> int | None:
    if not os.path.exists(_PS):
        return None
    try:
        out = subprocess.run(  # noqa: S603 - fixed argv
            [_PS, "-o", "rss=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return int(out) * 1024 if out.isdigit() else None


MAX_OUTPUT_BYTES = 64 * 1024 * 1024
MAX_STDERR_BYTES = 1024 * 1024


class _Drain:
    """Reads a pipe in a daemon thread, keeping at most `limit` bytes."""

    def __init__(self, stream: IO[bytes], limit: int) -> None:
        self._stream = stream
        self._limit = limit
        self._chunks: list[bytes] = []
        self._size = 0
        self.overflow = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            while chunk := self._stream.read(65536):
                if self._size + len(chunk) > self._limit:
                    self.overflow = True
                    continue  # keep reading so the child is never blocked on write
                self._chunks.append(chunk)
                self._size += len(chunk)
        finally:
            self._stream.close()

    def join(self) -> None:
        self._thread.join(timeout=10)

    def data(self) -> bytes:
        return b"".join(self._chunks)


@dataclass(frozen=True)
class LimitedRun:
    status: Literal["ok", "timeout", "memory_exceeded", "output_too_large"]
    returncode: int | None
    stdout: bytes
    peak_rss_bytes: int | None


def run_limited(
    argv: list[str],
    stdin_data: bytes,
    *,
    timeout_seconds: float,
    memory_mb: int,
    env: dict[str, str],
    max_output_bytes: int = MAX_OUTPUT_BYTES,
) -> LimitedRun:
    """Run any command with the parent-side limits used by the sandbox: wall-clock timeout,
    RSS polled via /bin/ps every 50 ms with a kill above `memory_mb`, and capped output.
    Pipes are drained concurrently. The memory cap is enforced only by polling, so a fast
    allocation can overshoot it before the next poll (see docs/runbook.md)."""
    cap_bytes = memory_mb * 1024 * 1024
    proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        close_fds=True,
    )
    assert proc.stdin is not None  # noqa: S101 - narrowing
    assert proc.stdout is not None  # noqa: S101 - narrowing
    assert proc.stderr is not None  # noqa: S101 - narrowing
    out = _Drain(proc.stdout, max_output_bytes)
    err = _Drain(proc.stderr, MAX_STDERR_BYTES)
    try:
        proc.stdin.write(stdin_data)
        proc.stdin.close()
    except BrokenPipeError:
        pass
    deadline = time.monotonic() + timeout_seconds
    peak = 0
    killed: Literal["timeout", "memory_exceeded", "output_too_large"] | None = None
    while proc.poll() is None:
        if time.monotonic() >= deadline:
            killed = "timeout"
            break
        if out.overflow:
            killed = "output_too_large"
            break
        rss = _rss_bytes(proc.pid)
        if rss is not None:
            peak = max(peak, rss)
            if rss > cap_bytes:
                killed = "memory_exceeded"
                break
        time.sleep(_POLL_SECONDS)
    if killed is not None:
        proc.kill()
        proc.wait()
    out.join()
    err.join()
    return LimitedRun(
        killed or "ok", proc.returncode, out.data() if not killed else b"", peak or None
    )


def run_sandboxed(
    func_ref: str,
    payload: dict[str, Any],
    *,
    timeout_seconds: float,
    memory_mb: int,
    extra_pythonpath: list[str] | None = None,
) -> SandboxResult:
    """Run `module:function(payload) -> dict` in a child process with limits."""
    paths = [_src_dir(), *(extra_pythonpath or [])]
    env = {
        "PATH": "/usr/bin:/bin",
        "PYTHONPATH": os.pathsep.join(paths),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
    }
    cmd = [
        sys.executable,
        "-m",
        "cargomind.adapters.uploads.sandbox_child",
        func_ref,
        str(memory_mb),
    ]
    cap_bytes = memory_mb * 1024 * 1024
    proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        close_fds=True,
    )
    assert proc.stdin is not None  # noqa: S101 - narrowing
    assert proc.stdout is not None  # noqa: S101 - narrowing
    assert proc.stderr is not None  # noqa: S101 - narrowing
    # Drain both pipes concurrently: a child writing more than the pipe buffer (e.g. a
    # rendered page) would otherwise block until the timeout.
    out = _Drain(proc.stdout, MAX_OUTPUT_BYTES)
    err = _Drain(proc.stderr, MAX_STDERR_BYTES)
    proc.stdin.write(json.dumps(payload).encode())
    proc.stdin.close()

    deadline = time.monotonic() + timeout_seconds
    peak = 0
    killed_by: str | None = None
    while proc.poll() is None:
        if time.monotonic() >= deadline:
            killed_by = "timeout"
            break
        if out.overflow:
            killed_by = "output_too_large"
            break
        rss = _rss_bytes(proc.pid)
        if rss is not None:
            peak = max(peak, rss)
            if rss > cap_bytes:
                killed_by = "parent_memory_watch"
                break
        time.sleep(_POLL_SECONDS)

    if killed_by is not None:
        proc.kill()
        proc.wait()
        out.join()
        err.join()
        status: SandboxStatus = (
            "timeout"
            if killed_by == "timeout"
            else "crashed"
            if killed_by == "output_too_large"
            else "memory_exceeded"
        )
        return SandboxResult(status, None, proc.returncode, peak or None, killed_by)

    out.join()
    err.join()
    stdout = out.data()
    returncode = proc.returncode
    if returncode == MEMORY_EXIT_CODE:
        return SandboxResult("memory_exceeded", None, returncode, peak or None, "child_watchdog")
    if returncode != 0:
        return SandboxResult("crashed", None, returncode, peak or None, None, "nonzero exit")
    try:
        parsed = json.loads(stdout)
    except json.JSONDecodeError:
        return SandboxResult("crashed", None, returncode, peak or None, None, "invalid output")
    if not isinstance(parsed, dict) or not isinstance(parsed.get("result"), dict):
        return SandboxResult("crashed", None, returncode, peak or None, None, "invalid output")
    return SandboxResult(
        "ok",
        parsed["result"],
        returncode,
        peak or None,
        None,
        None,
        {"rlimit_applied": parsed.get("rlimit_applied")},
    )
