"""Export one DEV synthetic page and its real extracted fields for the Home product shot.

The Home hero shows Document Inspection with a "Synthetic example": one page of a DEV
bundle, the fields the model actually extracted from it during a dev pass (`--run-label`,
default "dev pass 3"), and the evidence
excerpt highlighted where it really appears on the page. This script makes that a static,
reproducible export of real data; nothing is invented.

- Reads a COPY of a dev-run database (pass the copy's path; the run directory under eval/
  is never written) through the backend's own field service, so values and value kinds are
  exactly what the API serves.
- Refuses anything but a DEV bundle (held-out data is never read).
- Verifies the document's SHA-256 against the dataset file.
- Renders the page to PNG with pypdfium2 (the file is our own synthetic dev document) and
  finds each verified excerpt's position with a text search on the page's text layer.
- Makes no model calls and no network requests.

Usage (repo root):
  cp eval/runs/dev-pass-3/A/eval.db* /tmp/copy/ &&
  PYTHONPATH=backend/src backend/.venv/bin/python backend/scripts/export_home_example.py \\
    --db /tmp/copy/eval.db --bundle dev-02 --file doc3.pdf
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from cargomind.db.models import Document, Shipment
from cargomind.services import fields

REPO = Path(__file__).resolve().parents[2]
DEV = REPO / "eval" / "datasets" / "dev"
OUT = REPO / "frontend" / "src" / "app" / "home" / "example"
PAGE_WIDTH_PX = 880


def _boxes(page: Any, excerpt: str, width: float, height: float) -> list[dict[str, float]]:
    """Rectangles (fractions of the page) of the first text-layer match of `excerpt`."""
    textpage = page.get_textpage()
    try:
        first_line = excerpt.splitlines()[0]
        searcher = textpage.search(first_line, match_case=True)
        match = searcher.get_next()
        if match is None:
            return []
        start, count = match
        boxes = []
        for i in range(textpage.count_rects(start, count)):
            left, bottom, right, top = textpage.get_rect(i)
            boxes.append(
                {
                    "x": round(left / width, 4),
                    "y": round(1 - top / height, 4),
                    "w": round((right - left) / width, 4),
                    "h": round((top - bottom) / height, 4),
                }
            )
        return boxes
    finally:
        textpage.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--file", required=True)
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument("--run-label", default="dev pass 3")
    args = parser.parse_args()

    if not args.bundle.startswith("dev-"):
        sys.exit("refusing: only DEV bundles may be exported")
    source = (DEV / args.bundle / args.file).resolve()
    if DEV.resolve() not in source.parents or not source.is_file():
        sys.exit(f"refusing: {source} is not a file in the DEV dataset")
    if "eval/runs" in str(args.db.resolve()):
        sys.exit("refusing: pass a copy of the run database, not the run directory itself")
    sha = hashlib.sha256(source.read_bytes()).hexdigest()

    engine = create_engine(f"sqlite:///{args.db}")
    with Session(engine) as session:
        doc = session.scalars(
            select(Document)
            .join(Shipment, Shipment.id == Document.shipment_id)
            .where(Shipment.name == args.bundle, Document.original_filename == args.file)
        ).one()
        if doc.sha256 != sha:
            sys.exit("refusing: database document does not match the dataset file")
        rows = [
            f
            for f in fields.document_fields(session, doc.id)
            if f["page_number"] == args.page and f["raw_value"] is not None
        ]
        doc_type = doc.doc_type.value if doc.doc_type else None
    session.close()
    engine.dispose()
    if not rows:
        sys.exit("no extracted fields on that page")

    pdf = pdfium.PdfDocument(str(source))
    try:
        page = pdf[args.page - 1]
        width, height = page.get_size()
        image = page.render(scale=PAGE_WIDTH_PX / width).to_pil().convert("RGB")
        out_fields = []
        for f in rows:
            excerpt = f.get("source_excerpt") or ""
            out_fields.append(
                {
                    "path": f["field_path"],
                    "value": f["raw_value"],
                    "value_kind": f["value_kind"],
                    "excerpt": excerpt,
                    "excerpt_verified": bool(f.get("excerpt_verified")),
                    "boxes": _boxes(page, excerpt, width, height)
                    if excerpt and f.get("excerpt_verified")
                    else [],
                }
            )
    finally:
        pdf.close()

    first = rows[0]
    OUT.mkdir(parents=True, exist_ok=True)
    stem = f"{args.bundle}-{Path(args.file).stem}-p{args.page}"
    image.save(OUT / f"{stem}.png", format="PNG", optimize=True)
    data = {
        "label": "Synthetic example",
        "note": (
            "Static export of real data: a DEV synthetic document and the fields the model "
            f"extracted from it in {args.run_label}. Not customer data; not held-out data."
        ),
        "source": {
            "split": "dev",
            "bundle": args.bundle,
            "file": args.file,
            "sha256": sha,
            "doc_type": doc_type,
            "page": args.page,
            "page_aspect": round(height / width, 4),
        },
        "provenance": {
            "provider": first.get("provider"),
            "model": first.get("model"),
            "model_version": first.get("model_version"),
            "prompt_version": first.get("prompt_version"),
            "pipeline_version": first.get("pipeline_version"),
        },
        "fields": out_fields,
    }
    (OUT / f"{stem}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    size = f"{image.width}x{image.height}"
    print(f"wrote {stem}.png ({size}) and {stem}.json ({len(out_fields)} fields)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
