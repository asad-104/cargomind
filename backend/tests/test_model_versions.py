"""Listed-version check (ADR 0028), route default (ADR 0027)."""

from __future__ import annotations

from typing import Any

import pytest

from cargomind.adapters.model.base import ModelError
from cargomind.config import Settings
from cargomind.main import check_listed_versions
from cargomind.services import model_versions as mv
from tests.conftest import SettingsFactory

pytestmark = pytest.mark.unit
PRIMARY, FALLBACK, GEMMA = "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemma-4-31b-it"
LISTED = [
    {"name": f"models/{PRIMARY}", "version": "3.5-flash-lite-07-2026"},
    {"name": f"models/{FALLBACK}", "version": "3.1-flash-lite-05-2026"},
    {"name": f"models/{GEMMA}", "version": "001"},
    {"name": "models/no-version"},
]


def _settings(make_settings: SettingsFactory, **kw: Any) -> Settings:
    values: dict[str, Any] = {
        "gemini_primary_model": PRIMARY,
        "gemini_primary_listed_version": "3.5-flash-lite-07-2026",
        "gemini_second_arm_model": GEMMA,
        "gemini_second_arm_listed_version": "001",
    }
    values.update(kw)
    return make_settings(**values)


def test_listed_versions_strips_prefix_and_skips_missing() -> None:
    assert mv.listed_versions(LISTED) == {
        PRIMARY: "3.5-flash-lite-07-2026",
        FALLBACK: "3.1-flash-lite-05-2026",
        GEMMA: "001",
    }


def test_matching_versions_block_nothing(make_settings: SettingsFactory) -> None:
    assert mv.blocked_models(_settings(make_settings), LISTED) == {}


# AC-83
def test_changed_version_blocks_that_model_only(make_settings: SettingsFactory) -> None:
    s = _settings(make_settings, gemini_primary_listed_version="3.5-flash-lite-05-2026")
    assert mv.blocked_models(s, LISTED) == {PRIMARY: mv.CHANGED}


# AC-83
def test_model_missing_from_list_counts_as_changed(make_settings: SettingsFactory) -> None:
    listed = [m for m in LISTED if m["name"] != f"models/{GEMMA}"]
    assert mv.blocked_models(_settings(make_settings), listed) == {GEMMA: mv.CHANGED}


def test_incomplete_list_never_reports_changed(make_settings: SettingsFactory) -> None:
    partial = [m for m in LISTED if m["name"] != f"models/{GEMMA}"]
    assert mv.blocked_models(_settings(make_settings), partial, complete=False) == {
        GEMMA: mv.UNVERIFIED
    }
    wrong = _settings(make_settings, gemini_primary_listed_version="other")
    assert mv.blocked_models(wrong, partial, complete=False)[PRIMARY] == mv.CHANGED


# AC-83
def test_no_stored_value_is_unverified(make_settings: SettingsFactory) -> None:
    s = _settings(make_settings, gemini_fallback_model=FALLBACK)  # no fallback listed version
    assert mv.blocked_models(s, LISTED) == {FALLBACK: mv.UNVERIFIED}


# AC-83
def test_unreadable_list_blocks_every_configured_model(make_settings: SettingsFactory) -> None:
    assert mv.blocked_models(_settings(make_settings), None) == {
        PRIMARY: mv.UNVERIFIED,
        GEMMA: mv.UNVERIFIED,
    }


def test_evaluation_check(make_settings: SettingsFactory) -> None:
    s = _settings(make_settings)
    mv.check_for_evaluation(s, LISTED, [PRIMARY, GEMMA])  # passes
    with pytest.raises(mv.EvaluationBlockedError) as info:
        mv.check_for_evaluation(s, LISTED, [FALLBACK])  # not configured
    assert info.value.blocked == {FALLBACK: mv.UNVERIFIED}
    changed = _settings(make_settings, gemini_second_arm_listed_version="002")
    with pytest.raises(mv.EvaluationBlockedError) as info:
        mv.check_for_evaluation(changed, LISTED, [PRIMARY, GEMMA])
    assert info.value.blocked == {GEMMA: mv.CHANGED}


class _Gateway:
    def __init__(self, adapter: Any) -> None:
        self.adapter = adapter
        self.blocked: dict[str, str] = {}


# AC-83
def test_startup_check_sets_gateway_blocked(make_settings: SettingsFactory) -> None:
    from cargomind.adapters.model.gemini import GeminiAdapter

    class Lister(GeminiAdapter):
        def __init__(self, models: list[dict[str, Any]] | None) -> None:
            self.models = models

        last_list_pages, last_list_complete = 1, True

        def list_models(self, max_pages: int = 20, page_size: int = 1000) -> list[dict[str, Any]]:
            if self.models is None:
                raise ModelError("HTTP 503")
            return self.models

    s = _settings(make_settings, gemini_primary_listed_version="other")
    gw = _Gateway(Lister(LISTED))
    check_listed_versions(gw, s)  # type: ignore[arg-type]
    assert gw.blocked == {PRIMARY: mv.CHANGED}
    gw = _Gateway(Lister(None))
    check_listed_versions(gw, _settings(make_settings))  # type: ignore[arg-type]
    assert gw.blocked == {PRIMARY: mv.UNVERIFIED, GEMMA: mv.UNVERIFIED}


def test_page_image_route_defaults_to_image() -> None:  # ADR 0027
    assert Settings(_env_file=None).page_image_route == "image"
    assert Settings(_env_file=None, page_image_route="tesseract").page_image_route == "tesseract"
