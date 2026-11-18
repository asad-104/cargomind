"""Runner changes before dev pass 2: the cap check counts the selected arms only, and a
daily-quota pause is waited out (resume after the reset) instead of stopping the arm."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from cargomind.adapters.model.base import ChatRequest, ChatResult, DailyQuotaExceededError
from eval import arms
from eval.runner import selected_totals
from tests.test_eval_runner import GEMMA, PRIMARY, _Clock, _ctx

pytestmark = pytest.mark.unit


def test_cap_check_counts_only_the_selected_arms() -> None:
    est = {
        "A": {"requests": 101, "requests_upper": 112, "input_tokens": 1000},
        "G": {"requests": 101, "requests_upper": 112, "input_tokens": 900},
        "C": {"requests": 20, "requests_upper": 60, "input_tokens": 500},
    }
    needs = {"A": PRIMARY, "C": PRIMARY, "G": GEMMA}
    totals = selected_totals(est, needs, ["B", "A", "A-V", "A-R", "A-P", "C"])
    assert GEMMA not in totals  # G is not run, so it never counts against the Gemma cap
    assert totals[PRIMARY]["requests"] == 121 and totals[PRIMARY]["requests_upper"] == 172


def test_daily_quota_pause_is_waited_out_then_the_arm_finishes(tmp_path: Path) -> None:
    clock, sent = _Clock(), []
    pauses: list[dict[str, Any]] = []

    def responder(r: ChatRequest) -> ChatResult:
        sent.append(clock.t)
        if len(sent) == 1:
            raise DailyQuotaExceededError("per-day quota")
        return ChatResult("{}", 1, 1, r.model_id or "", "STOP", None)

    ctx = _ctx(tmp_path, responder, ["dev-04"], clock, pauses)
    rows = arms.run_workflow_arm(ctx, "A", PRIMARY, "image")
    assert len(rows) == 1  # resumed after the reset and finished
    assert pauses and pauses[0]["reason"] == "daily_quota_exhausted"
    assert max(clock.sleeps) >= 3600  # waited until the next midnight Pacific reset
    assert len(sent) > 1 and sent[1] > sent[0]
