"""Listing dataset bundle folders in tests: only real bundle directories, never hidden
files such as macOS Finder's .DS_Store."""

from __future__ import annotations

from pathlib import Path


def bundle_folders(split_dir: Path) -> list[Path]:
    return sorted(p for p in split_dir.iterdir() if p.is_dir() and not p.name.startswith("."))
