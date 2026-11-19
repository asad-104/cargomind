"""Held-out lock (pre-registration §4, §10). Any evaluation code path that would open a
held-out bundle refuses unless it is given the full manifest SHA-256 as an explicit
unlock value. The unlock is used once, for the single held-out run in Phase 7; it is not
used in Phase 4b."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

DATASETS = Path(__file__).resolve().parent / "datasets"
HELDOUT = DATASETS / "heldout"
FLAG = "--heldout-manifest-sha256"


class HeldoutLockedError(Exception):
    pass


def manifest_hash() -> str:
    data = json.loads((DATASETS / "manifest.json").read_text())
    return str(data["overall_sha256"])


def _is_heldout(path: Path) -> bool:
    resolved = path.resolve()
    return resolved == HELDOUT.resolve() or HELDOUT.resolve() in resolved.parents


def require_unlock(paths: Iterable[Path], unlock: str | None) -> None:
    """Raise unless no path is held-out, or `unlock` equals the full manifest hash."""
    if not any(_is_heldout(p) for p in paths):
        return
    if unlock is None or unlock != manifest_hash():
        raise HeldoutLockedError(
            f"held-out data is locked; pass {FLAG} with the full manifest SHA-256 to unlock"
        )


def split_dir(split: str, unlock: str | None) -> Path:
    path = DATASETS / split
    require_unlock([path], unlock)
    return path


def bundle_folders(path: Path) -> list[Path]:
    """The bundle folders in a split directory, sorted. Hidden entries (names starting
    with ".", such as macOS .DS_Store) are skipped: they are not bundles."""
    return sorted(p for p in path.iterdir() if not p.name.startswith("."))
