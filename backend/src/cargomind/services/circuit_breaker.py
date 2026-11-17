"""Per-model circuit breaker for provider 5xx errors (applies on top of the gateway's own
per-request backoff).

If more than `threshold` of the last `window` HTTP requests to a model ended in 5xx, the
breaker opens: the model is paused for `cooldown` seconds (no requests are sent, so a
pause costs nothing). After the pause one probe request is allowed. A 5xx on the probe
reopens the breaker for another cooldown; a success closes it and clears the window.
`consecutive` counts openings since the last success, so callers can give up after a
limit. Every opening is kept in `events`.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any


@dataclass
class CircuitBreaker:
    window: int = 10
    threshold: float = 0.5
    cooldown_seconds: float = 600.0
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    _recent: dict[str, deque[bool]] = field(default_factory=dict)
    _open_until: dict[str, datetime] = field(default_factory=dict)
    _probing: set[str] = field(default_factory=set)
    consecutive: dict[str, int] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    def check(self, model: str) -> datetime | None:
        """None if a request may be sent now; else the time the pause ends."""
        until = self._open_until.get(model)
        if until is None:
            return None
        if self.now() < until:
            return until
        del self._open_until[model]
        self._probing.add(model)  # exactly one probe follows
        return None

    def record(self, model: str, server_error: bool) -> datetime | None:
        """Record one HTTP outcome; returns the pause end if the breaker (re)opened."""
        if model in self._probing:
            self._probing.discard(model)
            if server_error:
                return self._open(model, "probe failed")
            self.consecutive[model] = 0
            self._recent.pop(model, None)
            return None
        recent = self._recent.setdefault(model, deque(maxlen=self.window))
        recent.append(server_error)
        if sum(recent) > self.window * self.threshold:
            return self._open(model, f"{sum(recent)} of last {len(recent)} requests 5xx")
        return None

    def _open(self, model: str, reason: str) -> datetime:
        until = self.now() + timedelta(seconds=self.cooldown_seconds)
        self._open_until[model] = until
        self._recent.pop(model, None)
        self.consecutive[model] = self.consecutive.get(model, 0) + 1
        self.events.append(
            {
                "model": model,
                "opened_at": self.now().isoformat(),
                "resume_at": until.isoformat(),
                "consecutive": self.consecutive[model],
                "reason": reason,
            }
        )
        return until
