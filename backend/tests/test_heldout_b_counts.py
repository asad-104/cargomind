"""The arm B input diagnostic prints counts only (eval/diagnostics/heldout_b_counts.py).

Run on DEV bundles only, with page text taken from the dev ground truth so no cache is
needed. No held-out file is opened: the held-out path is checked with the lock alone.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
from pathlib import Path

import pytest

from eval import guard
from eval.diagnostics import heldout_b_counts as diag

pytestmark = pytest.mark.unit

#: dev-08 has scanned pages; dev-02 is text-layer only.
BUNDLES = ["dev-02", "dev-08"]
KEY = re.compile(r"^[a-z_]+(?:\.[a-z_]+)*$")
VALUE = re.compile(r"^(?:-?\d+(?:\.\d+)?|\d{4}-\d{2}-\d{2} \d{2}:\d{2}|-)$")


def _folders() -> list[Path]:
    return [guard.DATASETS / "dev" / b for b in BUNDLES]


def _truth_reader(path: Path) -> list[tuple[str, str]]:
    """Page text as the generator wrote it, with the source the cache would record."""
    truth = json.loads((path.parent / "truth.json").read_text())
    doc = next(d for d in truth["documents"] if d["file"] == path.name)
    source = "ocr" if doc["scanned"] else "text_layer"
    return [(t, source) for t in doc["page_texts"]]


def _forbidden() -> set[str]:
    """Strings that must never appear in the output: values, page text and file names."""
    out: set[str] = set()
    for folder in _folders():
        truth = json.loads((folder / "truth.json").read_text())
        for d in truth["documents"]:
            out.add(d["file"])
            out.update(str(f["value"]) for f in d["fields"] if len(str(f["value"])) >= 4)
            out.update(line.strip() for t in d["page_texts"] for line in t.splitlines())
    return {s for s in out if len(s) >= 4 and not VALUE.match(s)}


def _assert_counts_only(lines: list[str]) -> None:
    assert lines
    forbidden = _forbidden()
    for line in lines:
        key, *values = line.split("\t")
        assert KEY.match(key), key
        assert values, line
        assert all(VALUE.match(v) for v in values), line
        assert not any(s in line for s in forbidden), "output contains document content"


def test_counts_are_numbers_under_fixed_keys() -> None:
    result = diag.count(_folders(), _truth_reader)
    assert result["documents"] > 0
    assert result["pages_ocr"] > 0  # dev-08's scans are covered
    assert result["truth_values_found_in_text_layer_text"] > 0
    assert result["label.attempted"] >= result["label.label_found"] > 0
    _assert_counts_only(diag.rows({"dev": dict(result)}))


def test_main_prints_only_keys_and_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guard, "bundle_folders", lambda _path: _folders())
    monkeypatch.setattr(diag, "cache_reader", lambda: (_truth_reader, [1.7e9]))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert diag.main(["--splits", "dev"]) == 0
    header, *lines = out.getvalue().splitlines()
    assert header == "key\tdev-pass-3"
    _assert_counts_only(lines)


def test_a_cache_miss_is_counted_not_read() -> None:
    result = diag.count(_folders(), lambda _path: None)
    assert result["documents_cache_miss"] == result["documents"] > 0
    assert "pages" not in result


def test_heldout_stays_locked_without_the_unlock() -> None:
    with pytest.raises(guard.HeldoutLockedError):
        diag.main(["--splits", "heldout"])
    with pytest.raises(guard.HeldoutLockedError):
        diag.main(["--splits", "heldout", guard.FLAG, "0" * 64])
