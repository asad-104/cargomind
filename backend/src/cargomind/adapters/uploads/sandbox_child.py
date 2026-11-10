"""Child-process entry point for sandboxed parsing (see sandbox.py).

Usage: python -m cargomind.adapters.uploads.sandbox_child module:function MEMORY_MB
"""

from __future__ import annotations

import importlib
import json
import os
import resource
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from cargomind.adapters.uploads.sandbox import MEMORY_EXIT_CODE

_WATCH_SECONDS = 0.01


def _peak_rss_bytes() -> int:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes, Linux reports kilobytes.
    return int(peak) if sys.platform == "darwin" else int(peak) * 1024


def _apply_rlimit(cap_bytes: int) -> bool:
    try:
        resource.setrlimit(resource.RLIMIT_AS, (cap_bytes, cap_bytes))
    except (ValueError, OSError):
        return False
    return True


def _start_watchdog(cap_bytes: int) -> None:
    def watch() -> None:
        while True:
            if _peak_rss_bytes() > cap_bytes:
                os._exit(MEMORY_EXIT_CODE)
            time.sleep(_WATCH_SECONDS)

    threading.Thread(target=watch, daemon=True).start()


def main() -> None:
    func_ref, memory_mb = sys.argv[1], int(sys.argv[2])
    cap_bytes = memory_mb * 1024 * 1024
    # Start the watchdog before lowering RLIMIT_AS: with a small cap the thread's stack
    # allocation could otherwise fail and be misreported as a crash.
    _start_watchdog(cap_bytes)
    rlimit_applied = _apply_rlimit(cap_bytes)
    try:
        payload = json.loads(sys.stdin.read())
        module_name, func_name = func_ref.split(":", 1)
        func: Callable[[dict[str, Any]], dict[str, Any]] = getattr(
            importlib.import_module(module_name), func_name
        )
        result = func(payload)
        output = json.dumps({"result": result, "rlimit_applied": rlimit_applied})
    except MemoryError:
        os._exit(MEMORY_EXIT_CODE)
    sys.stdout.write(output)
    sys.stdout.flush()


if __name__ == "__main__":
    main()
