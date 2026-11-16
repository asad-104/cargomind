"""Functions run inside the sandbox child process by tests (memory hog, sleeper)."""

from __future__ import annotations

import time
from typing import Any


def allocate(payload: dict[str, Any]) -> dict[str, Any]:
    chunks = []
    for _ in range(int(payload["chunks"])):
        chunks.append(b"x" * (int(payload["chunk_mb"]) * 1024 * 1024))
        time.sleep(float(payload.get("pause", 0)))
    return {"allocated_mb": len(chunks) * int(payload["chunk_mb"])}


def sleep(payload: dict[str, Any]) -> dict[str, Any]:
    time.sleep(float(payload["seconds"]))
    return {"slept": True}


def echo(payload: dict[str, Any]) -> dict[str, Any]:
    return {"echo": payload["value"]}


def report_rlimit(payload: dict[str, Any]) -> dict[str, Any]:
    import resource

    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    return {"soft": soft, "hard": hard}


def large_output(payload: dict[str, Any]) -> dict[str, Any]:
    return {"blob": "x" * int(payload["size"])}
