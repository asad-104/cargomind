"""Shared usage ledger (ADR 0041): one quota record for the app and every evaluation run."""

from __future__ import annotations

import multiprocessing
import shutil
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from cargomind.adapters.model.base import ChatRequest, ChatResult
from cargomind.adapters.model.fake import FakeModelAdapter
from cargomind.db.models import ModelCall
from cargomind.db.session import make_engine, make_session_factory
from cargomind.services import quota
from cargomind.services.model_gateway import CallContext, ModelGateway, PauseJob
from cargomind.services.ratelimit import RateLimiter
from cargomind.services.usage_ledger import (
    Reservation,
    UsageLedger,
    evaluation_source,
    import_model_calls,
)
from eval.arms import ArmContext
from eval.live import CapReachedError
from tests.conftest import SettingsFactory
from tests.helpers.ledger_worker import reserve_until_refused

pytestmark = pytest.mark.unit

MODEL = "gemini-3.5-flash-lite"
#: Noon Pacific, 2026-11-20 (20:00 UTC): well inside one quota day.
NOON = datetime(2026, 11, 20, 20, 0, tzinfo=UTC)
LIMITS = quota.ModelLimits(rpm=15, tpm=250_000, rpd=500)


def _req() -> ChatRequest:
    return ChatRequest(
        messages=[{"role": "user", "content": "x"}],
        schema_name="s",
        json_schema={},
        temperature=0.0,
        max_output_tokens=16,
    )


def _reserve(ledger: UsageLedger, now: datetime, estimate: int = 10, **kw: Any) -> Any:
    values: dict[str, Any] = {
        "source": "app",
        "provider": "gemini",
        "model": MODEL,
        "estimated_input_tokens": estimate,
        "limits": LIMITS,
        "now": now,
    }
    values.update(kw)
    return ledger.reserve(**values)


def test_counting_rules(tmp_path: Path) -> None:
    ledger = UsageLedger(tmp_path / "l.db")
    held = _reserve(ledger, NOON, estimate=700)
    assert isinstance(held, Reservation)
    # A reservation counts as a request and its estimate until it is completed.
    used = ledger.usage(MODEL, NOON)
    assert (used.requests_today, used.input_tokens_minute) == (1, 700)
    ledger.complete(held.id, status="succeeded", now=NOON, input_tokens=420, output_tokens=9)
    used = ledger.usage(MODEL, NOON)
    assert (used.requests_today, used.input_tokens_today, used.output_tokens_today) == (1, 420, 9)
    # A failed call without reported usage counts as a request with 0 tokens.
    failed = _reserve(ledger, NOON)
    ledger.complete(failed.id, status="rate_limited", now=NOON, http_status=429)
    # A request never sent is cancelled and does not count.
    ledger.cancel(_reserve(ledger, NOON).id)
    # Cache hits are recorded but never count.
    ledger.record(source="app", provider="gemini", model=MODEL, status="cache_hit", now=NOON)
    used = ledger.usage(MODEL, NOON)
    assert (used.requests_today, used.input_tokens_today, used.cache_hits_today) == (2, 420, 1)
    with pytest.raises(ValueError, match="cannot complete"):
        ledger.complete(held.id, status="reserved", now=NOON)


# AC-100
def test_rpm_and_rpd_are_shared_by_every_source(tmp_path: Path) -> None:
    ledger = UsageLedger(tmp_path / "l.db")
    limits = quota.ModelLimits(rpm=3, tpm=250_000, rpd=5)
    for source in ("app", evaluation_source("dev-pass-9"), "app"):
        assert isinstance(_reserve(ledger, NOON, source=source, limits=limits), Reservation)
    # The fourth request in the minute waits, whoever sends it.
    wait = _reserve(ledger, NOON, source=evaluation_source("dev-pass-9"), limits=limits)
    assert isinstance(wait, quota.QuotaDecision) and wait.reason == "RPM limit"
    assert wait.wait_seconds == pytest.approx(60.0)
    later = NOON + timedelta(minutes=2)
    for _ in range(2):
        assert isinstance(_reserve(ledger, later, limits=limits), Reservation)
    # The day's fifth request was the last one, for the app and for evaluation alike.
    done = _reserve(ledger, later + timedelta(minutes=2), source="evaluation:x", limits=limits)
    assert isinstance(done, quota.QuotaDecision) and done.daily_exhausted
    assert done.reset_at == quota.next_reset(later)
    # After midnight Pacific the quota is back.
    assert isinstance(_reserve(ledger, quota.next_reset(later), limits=limits), Reservation)


# AC-100
def test_reservation_is_atomic_across_processes(tmp_path: Path) -> None:
    """Four processes race for a 40-request day: exactly 40 are granted, never more."""
    path = str(tmp_path / "l.db")
    UsageLedger(Path(path))
    spawn = multiprocessing.get_context("spawn")
    with spawn.Pool(4) as pool:
        granted = pool.starmap(
            reserve_until_refused,
            [(path, f"evaluation:p{i}", NOON.isoformat(), 40) for i in range(4)],
        )
    assert sum(granted) == 40
    assert UsageLedger(Path(path)).usage("m", NOON).requests_today == 40


def _gateway(
    settings: Any, root: Path, ledger_path: Path, source: str, responder: Any
) -> tuple[ModelGateway, FakeModelAdapter]:
    db = root / "app.db"
    shutil.copy(Path(settings.database_url.removeprefix("sqlite:///")), db)
    fake = FakeModelAdapter(responder, model_id=MODEL)
    return (
        ModelGateway(
            fake,
            settings,
            make_session_factory(make_engine(f"sqlite:///{db}")),
            limiter=RateLimiter(100_000.0),
            now=lambda: NOON,
            ledger=UsageLedger(ledger_path),
            source=source,
        ),
        fake,
    )


# AC-100
def test_simulated_day_app_and_runner_never_exceed_the_daily_quota_together(
    tmp_path: Path, make_settings: SettingsFactory
) -> None:
    """The app worker and an evaluation runner share one free-tier day (RPD 24), each with
    its own database, in parallel threads. Together they send exactly 24 requests, then both
    pause with daily_quota_exhausted; nothing is sent beyond the quota."""
    settings = make_settings(
        gemini_primary_model=MODEL,
        gemini_fallback_model="",
        gemini_primary_rpd=24,
        gemini_primary_rpm=10_000,
        gemini_primary_tpm=10_000_000,
    )
    ledger_path = tmp_path / "shared-ledger.db"

    def answer(r: ChatRequest) -> ChatResult:
        time.sleep(0.002)  # a request takes a moment, so the two sides interleave
        return ChatResult("{}", 100, 10, MODEL)

    sides = {}
    for name, source, mode in (
        ("app", "app", "app"),
        ("runner", evaluation_source("dev-pass-sim"), "evaluation"),
    ):
        root = tmp_path / name
        root.mkdir()
        sides[name] = (*_gateway(settings, root, ledger_path, source, answer), mode)
    start = threading.Barrier(len(sides))
    pauses: dict[str, str] = {}
    errors: list[BaseException] = []

    def run(name: str) -> None:
        gateway, _, mode = sides[name]
        start.wait()
        for page in range(1, 100):
            try:
                gateway.chat(
                    _req(),
                    CallContext(None, None, page, "p", mode=mode),  # type: ignore[arg-type]
                )
            except PauseJob as pause:
                pauses[name] = pause.reason
                return
            except BaseException as exc:  # noqa: BLE001 - surfaced by the assertion below
                errors.append(exc)
                return

    threads = [threading.Thread(target=run, args=(n,)) for n in sides]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not errors, errors
    sent = {name: len(fake.calls) for name, (_, fake, _) in sides.items()}
    assert sum(sent.values()) == 24, sent
    assert all(n > 0 for n in sent.values()), sent
    assert pauses == {"app": "daily_quota_exhausted", "runner": "daily_quota_exhausted"}
    ledger = UsageLedger(ledger_path)
    assert ledger.usage(MODEL, NOON).requests_today == 24
    kinds = ledger.totals_by_kind(quota.day_start(NOON), quota.next_reset(NOON))
    assert (kinds["app"].requests, kinds["evaluation"].requests) == (sent["app"], sent["runner"])
    assert ledger.evaluation_runs(quota.day_start(NOON), quota.next_reset(NOON)) == [
        {"run_id": "dev-pass-sim", "requests": sent["runner"], "input_tokens": 100 * sent["runner"]}
    ]


def test_a_cap_refusal_before_sending_does_not_count(
    tmp_path: Path, make_settings: SettingsFactory
) -> None:
    def refuse(r: ChatRequest) -> ChatResult:
        raise CapReachedError(MODEL, "cap")

    settings = make_settings(gemini_primary_model=MODEL)
    gateway, _ = _gateway(settings, tmp_path, tmp_path / "l.db", "evaluation:x", refuse)
    with pytest.raises(CapReachedError):
        gateway.chat(
            _req(),
            CallContext(None, None, 1, "p", mode="evaluation"),
        )
    assert gateway.ledger.usage(MODEL, NOON).requests_today == 0


# AC-100
def test_history_import_is_idempotent_and_never_double_counts(
    tmp_path: Path, make_settings: SettingsFactory
) -> None:
    settings = make_settings(gemini_primary_model=MODEL)
    gateway, _ = _gateway(
        settings, tmp_path, tmp_path / "l.db", "app", lambda r: ChatResult("{}", 7, 1, MODEL)
    )
    gateway.chat(_req(), CallContext(None, None, 1, "p"))
    with gateway._session_factory() as session:
        rows = list(session.query(ModelCall))
        # An earlier call, made before the ledger existed.
        old = ModelCall(
            provider="gemini",
            model=MODEL,
            model_version="v",
            prompt_version="p",
            input_tokens=5,
            output_tokens=1,
            latency_ms=1,
            status="succeeded",
            created_at=NOON - timedelta(hours=1),
        )
        session.add(old)
        session.commit()
        rows = list(session.query(ModelCall))
    since = NOON - timedelta(days=32)
    import_model_calls(gateway.ledger, rows, since)
    import_model_calls(gateway.ledger, rows, since)
    used = gateway.ledger.usage(MODEL, NOON)
    assert (used.requests_today, used.input_tokens_today) == (2, 12)


# AC-100
def test_evaluation_workspaces_write_the_base_ledger(
    tmp_path: Path, make_settings: SettingsFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An arm's workspace has its own data directory, but its gateway writes the app's
    ledger, labelled with the run ID."""
    monkeypatch.delenv("USAGE_LEDGER_PATH")
    settings = make_settings(data_dir=tmp_path / "app-data")
    ctx = ArmContext(
        tmp_path / "runs" / "dev-pass-sim",
        "dev",
        [],
        settings,
        adapter=FakeModelAdapter(lambda r: ChatResult("{}", 1, 1), model_id=MODEL),
    )
    ws = ctx.workspace("A")
    assert ws.settings.data_dir != settings.data_dir
    assert ws.settings.ledger_path == tmp_path / "app-data" / "usage-ledger.db"
    gateway = ctx.gateway(ws)
    assert gateway.ledger.path == settings.ledger_path
    assert gateway.source == "evaluation:dev-pass-sim"
