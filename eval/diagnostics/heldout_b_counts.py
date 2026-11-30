"""Counts-only diagnostic of arm B's input and rule hits (docs/evaluation/heldout-b-diagnostic.md).

Answers whether arm B received valid page text in a run, and how often its rule families
matched. Output is fixed labels and numbers only (plus the cache write time as a date):
no value, excerpt, document text, field name or file name is ever printed. Keys are built
from constants in this module, never from data.

It reads the shared page-text cache by the same key as `eval.pagetext.PageText.read`; it
runs no OCR, makes no model call and writes nothing. Held-out bundles are read only with
the held-out unlock (eval/guard.py). Usage, from the repository root:

    PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.diagnostics.heldout_b_counts \
        --heldout-manifest-sha256 <full manifest hash>

prints one row per key: `key<TAB>dev pass 3<TAB>heldout-1`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import statistics
import subprocess
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from cargomind.pipeline.schemas import PAGE_SCHEMAS
from cargomind.pipeline.types import DocType
from eval import baseline as b
from eval import guard
from eval.pagetext import CACHE

ROOT = Path(__file__).resolve().parents[2]
#: The runs compared in heldout-b-diagnostic.md.
RUNS = {"dev": "dev-pass-3", "heldout": "heldout-1"}

#: [(text, source)] per page, or None when the page text is not available.
PageReader = Callable[[Path], list[tuple[str, str]] | None]

# Layout-independent probes (not B rules): is a token of this shape in the text at all?
DATE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|"
    r"\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}|"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4})\b",
    re.IGNORECASE,
)
CURRENCY = re.compile(r"\b(?:USD|EUR|GBP|CNY|JPY|CHF|AUD|CAD|HKD|SGD|INR|KRW|SEK|NOK|DKK)\b")

SOURCES = ("text_layer", "ocr", "unavailable")
FAMILIES = {
    "label": ("attempted", "label_found", "value_extracted"),
    "party": ("attempted", "label_found", "value_extracted"),
    "container": ("attempted", "label_found", "value_extracted"),
    "table": ("attempted", "header_found", "rows_extracted_pages", "cells_extracted"),
}
DIST = ("n", "min", "median", "max", "zero")


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def tesseract_engine() -> str:
    """The Tesseract version line, as `PageText` puts it in the cache key."""
    try:
        out = subprocess.run(
            ["tesseract", "--version"],  # noqa: S607 - the configured default command
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return "unavailable"
    return (out.stdout or out.stderr).splitlines()[0].strip()


def cache_reader(cache: Path = CACHE) -> tuple[PageReader, list[float]]:
    """A page reader over the shared page-text cache, and the list it fills with the cache
    files' modification times."""
    engine = tesseract_engine()
    mtimes: list[float] = []

    def read(path: Path) -> list[tuple[str, str]] | None:
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        f = cache / f"{hashlib.sha256(f'{sha}:{engine}'.encode()).hexdigest()}.json"
        if not f.exists():
            return None
        mtimes.append(f.stat().st_mtime)
        return [(p["text"], p["source"]) for p in json.loads(f.read_text())]

    return read, mtimes


def _label_found(lines: list[str], labels: tuple[str, ...], head: bool = False) -> bool:
    for label in labels:
        start = "^" if head else r"(?:^|\s)"
        end = r"[.:]?(?:\s|$)" if head else r"[.:]?"
        pat = re.compile(rf"{start}{b.flex(label)}{end}", re.IGNORECASE)
        if any(pat.search(line) for line in lines):
            return True
    return False


def rule_counts(doc_type: DocType, text: str, c: Counter[str]) -> None:
    """Attempts and matches of each B rule family on one page, as B runs them."""
    if doc_type not in PAGE_SCHEMAS:
        c["pages_without_schema"] += 1
        return
    allowed = set(PAGE_SCHEMAS[doc_type].model_fields)
    lines = [b.clean_line(ln) for ln in text.splitlines() if b.clean_line(ln)]
    for name in b.LABELS:
        if name in allowed:
            c["label.attempted"] += 1
            c["label.label_found"] += _label_found(lines, b.LABELS[name])
            c["label.value_extracted"] += b._scalar(lines, name) is not None
    for name in b.PARTY_LABELS:
        if name in allowed:
            c["party.attempted"] += 1
            c["party.label_found"] += _label_found(lines, b.PARTY_LABELS[name], head=True)
            c["party.value_extracted"] += bool(b._party(lines, name))
    if "container_numbers" in allowed:
        c["container.attempted"] += 1
        c["container.label_found"] += _label_found(lines, b.CONTAINER_LABELS)
        c["container.value_extracted"] += bool(b._containers(lines))
    if "line_items" in allowed:
        c["table.attempted"] += 1
        c["table.header_found"] += any(b._header(ln) is not None for ln in lines)
        rows = b._lines(lines)
        c["table.rows_extracted_pages"] += bool(rows)
        c["table.cells_extracted"] += len(rows)


def _dist(prefix: str, xs: list[int]) -> dict[str, float]:
    if not xs:
        return {f"{prefix}.n": 0}
    return {
        f"{prefix}.n": len(xs),
        f"{prefix}.min": min(xs),
        f"{prefix}.median": float(statistics.median(xs)),
        f"{prefix}.max": max(xs),
        f"{prefix}.zero": sum(1 for x in xs if x == 0),
    }


def _fields_per_document(run_db: Path) -> list[int]:
    db = sqlite3.connect(f"file:{run_db}?mode=ro", uri=True)
    try:
        return [
            int(n)
            for (n,) in db.execute(
                "select count(f.id) from documents d left join extracted_fields f "
                "on f.document_id = d.id group by d.id"
            )
        ]
    finally:
        db.close()


def count(folders: list[Path], read: PageReader, run_db: Path | None = None) -> dict[str, float]:
    """All counts for one split. Keys are constants; values are numbers."""
    chars: dict[str, list[int]] = {s: [] for s in SOURCES}
    generator: list[int] = []
    c: Counter[str] = Counter()
    for folder in folders:
        truth = json.loads((folder / "truth.json").read_text())
        for d in truth["documents"]:
            c["documents"] += 1
            pages = read(folder / d["file"])
            if pages is None:
                c["documents_cache_miss"] += 1
                continue
            got = b.classify_document([t for t, _ in pages])
            true_type = DocType(d["doc_type"])
            c["classified_as_true_type"] += got == true_type
            c["classified_other_unknown"] += got == DocType.other_unknown
            c["classified_wrong_known_type"] += got not in (true_type, DocType.other_unknown)
            gens: list[str] = d.get("page_texts") or []
            for i, (text, src) in enumerate(pages):
                src = src if src in SOURCES else "unavailable"
                c["pages"] += 1
                c[f"pages_{src}"] += 1
                chars[src].append(len(text))
                if i < len(gens) and gens[i]:
                    generator.append(len(gens[i]))
                    c["chars_received_total"] += len(text)
                    c["chars_generator_total"] += len(gens[i])
                if src != "unavailable":
                    rule_counts(got, text, c)
                c["probe.container_shaped_tokens"] += len(b._CONTAINER.findall(text))
                c["probe.pages_with_container_shaped_token"] += bool(b._CONTAINER.search(text))
                c["probe.pages_with_date_token"] += bool(DATE.search(text))
                c["probe.pages_with_currency_code"] += bool(CURRENCY.search(text))
            for f in d["fields"]:
                value = _norm(str(f["value"]))
                page = int(f.get("page") or 1)
                if not value or page > len(pages):
                    continue
                text, src = pages[page - 1]
                src = src if src in SOURCES else "unavailable"
                c[f"truth_values_on_{src}_pages"] += 1
                c[f"truth_values_found_in_{src}_text"] += value in _norm(text)
                if page - 1 < len(gens):
                    c["truth_values_found_in_generator_text"] += value in _norm(gens[page - 1])
                c["truth_container_values"] += str(f["path"]).startswith("container_numbers")
    out: dict[str, float] = {}
    for src in SOURCES:
        out.update(_dist(f"chars.{src}", chars[src]))
    out.update(_dist("chars.generator", generator))
    if run_db is not None and run_db.exists():
        out.update(_dist("b_fields_per_document", _fields_per_document(run_db)))
    out.update(sorted(c.items()))
    return out


def _when(ts: list[float], pick: Callable[[list[float]], float]) -> str:
    return f"{datetime.fromtimestamp(pick(ts)):%Y-%m-%d %H:%M}" if ts else "-"


def _fmt(v: float | str) -> str:
    if isinstance(v, str):
        return v
    return f"{v:g}" if isinstance(v, float) else str(v)


def rows(results: dict[str, dict[str, float | str]]) -> list[str]:
    """`key<TAB>value per split` rows, in a stable order."""
    splits = list(results)
    keys = list(dict.fromkeys(k for r in results.values() for k in r))
    return ["\t".join([k, *(_fmt(results[s].get(k, 0)) for s in splits)]) for k in keys]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--splits", nargs="+", default=["dev", "heldout"], choices=list(RUNS))
    parser.add_argument(guard.FLAG, dest="unlock", default=None)
    args = parser.parse_args(argv)
    results: dict[str, dict[str, float | str]] = {}
    for split in args.splits:
        folders = guard.bundle_folders(guard.split_dir(split, args.unlock))
        read, mtimes = cache_reader()
        db = ROOT / "eval" / "runs" / RUNS[split] / "B" / "eval.db"
        res: dict[str, float | str] = dict(count(folders, read, db))
        res["cache_written.first"] = _when(mtimes, min)
        res["cache_written.last"] = _when(mtimes, max)
        results[split] = res
    print("\t".join(["key", *(RUNS[s] for s in args.splits)]))
    for row in rows(results):
        print(row)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
