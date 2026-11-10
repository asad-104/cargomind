"""Client-side rate limiter for model calls (ADR 0006, spec AC-14).

Spaces requests at least 1/rps seconds apart. Clock and sleep are injectable so
tests run on a fake clock.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable


class RateLimiter:
    def __init__(
        self,
        requests_per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if requests_per_second <= 0:
            raise ValueError("requests_per_second must be positive")
        self.interval = 1.0 / requests_per_second
        self._clock = clock
        self._sleep = sleep
        self._next_allowed: float | None = None
        self._lock = threading.Lock()

    def acquire(self) -> float:
        """Block until a request may be sent; returns the seconds waited."""
        with self._lock:
            now = self._clock()
            start = now if self._next_allowed is None else max(now, self._next_allowed)
            self._next_allowed = start + self.interval
        wait = start - now
        if wait > 0:
            self._sleep(wait)
        return wait
