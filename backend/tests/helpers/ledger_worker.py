"""A separate process that reserves requests in a shared usage ledger (test_usage_ledger)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from cargomind.services import quota
from cargomind.services.usage_ledger import Reservation, UsageLedger


def reserve_until_refused(path: str, source: str, now_iso: str, rpd: int) -> int:
    """Reserve one request at a time until the ledger refuses; return how many were granted."""
    ledger = UsageLedger(Path(path))
    now = datetime.fromisoformat(now_iso)
    limits = quota.ModelLimits(rpm=1_000_000, tpm=1_000_000_000, rpd=rpd)
    granted = 0
    while True:
        got = ledger.reserve(
            source=source,
            provider="fake",
            model="m",
            estimated_input_tokens=1,
            limits=limits,
            now=now,
        )
        if not isinstance(got, Reservation):
            return granted
        ledger.complete(got.id, status="succeeded", now=now, input_tokens=1, output_tokens=1)
        granted += 1
