"""Listed-version check (ADR 0028).

At app start and at evaluation start, the dated `version` of each configured model is read
from GET /v1beta/models and compared with the stored verified value
(`GEMINI_*_LISTED_VERSION`). A difference, or a model missing from the list, blocks that
model: calls pause with `model_version_changed` until a person updates the stored value.
If no value is stored, or the list cannot be read, the model is blocked with
`model_version_unverified`.

Limitation: this only detects changes that Google exposes in models.list. A re-route that
keeps the same listed version, and the per-call `modelVersion` (which echoes the model ID,
feasibility test 2026-11-16), cannot reveal a change behind the same name.
"""

from __future__ import annotations

from typing import Any

from cargomind.config import Settings

CHANGED = "model_version_changed"
UNVERIFIED = "model_version_unverified"
ROLES = ("primary", "fallback", "second_arm")


def listed_versions(models: list[dict[str, Any]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for model in models:
        name = str(model.get("name", "")).removeprefix("models/")
        version = model.get("version")
        if name and isinstance(version, str):
            out[name] = version
    return out


def configured_models(settings: Settings) -> dict[str, str]:
    """role → model ID, for configured roles only."""
    return {
        role: getattr(settings, f"gemini_{role}_model")
        for role in ROLES
        if getattr(settings, f"gemini_{role}_model")
    }


def blocked_models(
    settings: Settings, models: list[dict[str, Any]] | None, complete: bool = True
) -> dict[str, str]:
    """model ID → pause reason for every configured model that may not be used. With an
    incomplete list, a model that is not in it is unverified, not changed."""
    configured = configured_models(settings)
    if models is None:  # the list could not be read
        return {model: UNVERIFIED for model in configured.values()}
    listed = listed_versions(models)
    blocked: dict[str, str] = {}
    for role, model in configured.items():
        expected = getattr(settings, f"gemini_{role}_listed_version")
        if not expected or (model not in listed and not complete):
            blocked[model] = UNVERIFIED
        elif listed.get(model) != expected:
            blocked[model] = CHANGED
    return blocked


VERIFIED, DISABLED = "verified", "disabled"


def status_table(settings: Settings, blocked: dict[str, str]) -> list[dict[str, str]]:
    """Per configured model, from the startup check (AC-85): `verified`, `changed`,
    `unverified`, or `disabled` (a fallback without both its verified and listed versions,
    ADR 0028). Reads no API; `blocked` is the result of the check made at app start."""
    out: list[dict[str, str]] = []
    for role, model in configured_models(settings).items():
        if role == "fallback" and not (
            settings.gemini_fallback_verified_version and settings.gemini_fallback_listed_version
        ):
            status = DISABLED
        elif blocked.get(model) == CHANGED:
            status = "changed"
        elif model in blocked:
            status = "unverified"
        else:
            status = VERIFIED
        out.append({"role": role, "model": model, "status": status})
    return out


class EvaluationBlockedError(Exception):
    """Raised at evaluation start when a model the run will use is blocked."""

    def __init__(self, blocked: dict[str, str]) -> None:
        super().__init__(", ".join(f"{m}: {r}" for m, r in sorted(blocked.items())))
        self.blocked = blocked


def check_for_evaluation(
    settings: Settings, models: list[dict[str, Any]] | None, use: list[str]
) -> None:
    """Evaluation start (ADR 0028): every model the run uses must pass the listed-version
    check, read from models.list immediately before the run; otherwise no request is made.
    Unconfigured models are blocked as unverified."""
    blocked = blocked_models(settings, models)
    configured = set(configured_models(settings).values())
    bad = {m: blocked.get(m, UNVERIFIED) for m in use if m in blocked or m not in configured}
    if bad:
        raise EvaluationBlockedError(bad)
