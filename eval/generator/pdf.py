"""Deterministic page rendering: text-layer PDFs (pypdf) and scan-like image PDFs.

Both writers produce byte-identical output for identical input: no timestamps, no random
IDs. Scans are drawn with Pillow, degraded with seeded noise, blur and a slight rotation,
JPEG-encoded and embedded with pypdf (Pillow's own PDF writer stamps the current time).
"""

from __future__ import annotations

import io
import random
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    StreamObject,
)

PAGE_W, PAGE_H = 612, 792
FONTS = {
    "F1": "Helvetica",
    "F2": "Helvetica-Bold",
    "F3": "Times-Roman",
    "F4": "Times-Bold",
    "F5": "Courier",
    "F6": "Courier-Bold",
}
BOLD = {"F1": "F2", "F3": "F4", "F5": "F6"}
SCAN_DPI = 150


@dataclass(frozen=True)
class Text:
    x: float
    y: float
    text: str
    font: str = "F1"
    size: float = 9.5


@dataclass(frozen=True)
class Rule:
    x1: float
    y1: float
    x2: float
    y2: float
    width: float = 0.6


@dataclass
class PageLayout:
    texts: list[Text] = field(default_factory=list)
    rules: list[Rule] = field(default_factory=list)

    def plain_text(self) -> str:
        """Reading-order text: rows top to bottom, items left to right, two spaces apart."""
        rows: dict[float, list[Text]] = {}
        for t in self.texts:
            rows.setdefault(round(t.y, 1), []).append(t)
        return "\n".join(
            "  ".join(t.text for t in sorted(rows[y], key=lambda t: t.x))
            for y in sorted(rows, reverse=True)
        )


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _resources() -> DictionaryObject:
    fonts = DictionaryObject()
    for key, base in FONTS.items():
        fonts[NameObject(f"/{key}")] = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject(f"/{base}"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }
        )
    return DictionaryObject({NameObject("/Font"): fonts})


def text_pdf(pages: list[PageLayout]) -> bytes:
    """A text-layer PDF; text in reading order so extraction follows the layout."""
    writer = PdfWriter()
    for layout in pages:
        page = writer.add_blank_page(width=PAGE_W, height=PAGE_H)
        ops: list[str] = []
        for r in layout.rules:
            ops.append(f"{r.width:.2f} w {r.x1:.1f} {r.y1:.1f} m {r.x2:.1f} {r.y2:.1f} l S")
        for t in sorted(layout.texts, key=lambda t: (-round(t.y, 1), t.x)):
            ops.append(
                f"BT /{t.font} {t.size:.1f} Tf {t.x:.1f} {t.y:.1f} Td ({_escape(t.text)}) Tj ET"
            )
        content = DecodedStreamObject()
        content.set_data("\n".join(ops).encode("cp1252"))
        page[NameObject("/Contents")] = writer._add_object(content)
        page[NameObject("/Resources")] = _resources()
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _font(size_px: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.load_default(size=size_px)
    assert isinstance(font, ImageFont.FreeTypeFont)  # noqa: S101 - Pillow >= 10.1
    return font


def scan_image(layout: PageLayout, rng: random.Random, noise: float) -> Image.Image:
    """Draw the page at SCAN_DPI, then degrade it like a scan (seeded)."""
    k = SCAN_DPI / 72
    img = Image.new("L", (round(PAGE_W * k), round(PAGE_H * k)), color=255)
    draw = ImageDraw.Draw(img)
    for r in layout.rules:
        draw.line(
            [(r.x1 * k, (PAGE_H - r.y1) * k), (r.x2 * k, (PAGE_H - r.y2) * k)],
            fill=40,
            width=max(1, round(r.width * k)),
        )
    for t in layout.texts:
        size = round(t.size * k)
        draw.text((t.x * k, (PAGE_H - t.y) * k - size * 0.8), t.text, fill=0, font=_font(size))
    angle = rng.uniform(-0.8, 0.8)
    img = img.rotate(angle, resample=Image.Resampling.BILINEAR, fillcolor=255)
    px = img.load()
    assert px is not None  # noqa: S101
    for _ in range(int(img.width * img.height * noise)):
        x, y = rng.randrange(img.width), rng.randrange(img.height)
        px[x, y] = 0 if rng.random() < 0.5 else 255
    return img.filter(ImageFilter.GaussianBlur(radius=rng.uniform(0.4, 0.8)))


def scan_pdf(pages: list[PageLayout], seed: int, noise: float = 0.01) -> bytes:
    """An image-only PDF (no text layer), one JPEG per page."""
    rng = random.Random(seed)  # noqa: S311 - deterministic synthetic noise, not security
    writer = PdfWriter()
    for layout in pages:
        img = scan_image(layout, rng, noise)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=70, optimize=False)
        xobj = StreamObject()
        xobj._data = buf.getvalue()
        xobj.update(
            {
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(img.width),
                NameObject("/Height"): NumberObject(img.height),
                NameObject("/ColorSpace"): NameObject("/DeviceGray"),
                NameObject("/BitsPerComponent"): NumberObject(8),
                NameObject("/Filter"): NameObject("/DCTDecode"),
            }
        )
        page = writer.add_blank_page(width=PAGE_W, height=PAGE_H)
        ref = writer._add_object(xobj)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): ref})}
        )
        content = DecodedStreamObject()
        content.set_data(f"q {PAGE_W} 0 0 {PAGE_H} 0 0 cm /Im0 Do Q".encode())
        page[NameObject("/Contents")] = writer._add_object(content)
        page[NameObject("/MediaBox")] = ArrayObject(
            [FloatObject(0), FloatObject(0), FloatObject(PAGE_W), FloatObject(PAGE_H)]
        )
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
