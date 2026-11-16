"""Generate test files in code: tiny PDFs (pypdf), images (Pillow), malformed inputs."""

from __future__ import annotations

import io
import zlib

from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    StreamObject,
)


def _font_resources() -> DictionaryObject:
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    return DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})


def make_pdf(pages: int = 1, text: str | None = None, encrypt_password: str | None = None) -> bytes:
    writer = PdfWriter()
    for index in range(pages):
        page = writer.add_blank_page(width=612, height=792)
        label = text if text is not None else f"Synthetic test page {index + 1}"
        content = DecodedStreamObject()
        content.set_data(f"BT /F1 12 Tf 72 720 Td ({label}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(content)
        page[NameObject("/Resources")] = _font_resources()
    if encrypt_password is not None:
        writer.encrypt(encrypt_password, algorithm="RC4-128")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def make_flate_bomb_pdf(decompressed_bytes: int) -> bytes:
    """One page whose content stream inflates to `decompressed_bytes` (compresses tiny)."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    stream = StreamObject()
    stream._data = zlib.compress(b" " * decompressed_bytes, 9)
    stream[NameObject("/Filter")] = NameObject("/FlateDecode")
    stream[NameObject("/Length")] = NumberObject(len(stream._data))
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def malformed_pdf() -> bytes:
    return b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\nthis is not a valid pdf body\n" + bytes(range(256)) * 4


def make_png(width: int = 64, height: int = 32, mode: str = "RGB") -> bytes:
    img = Image.new(mode, (width, height), color=0 if mode == "1" else (200, 210, 220))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def make_jpeg(width: int = 64, height: int = 32) -> bytes:
    img = Image.new("RGB", (width, height), color=(120, 130, 140))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    return buf.getvalue()


def multipart_body(
    filename_bytes: bytes, content: bytes, boundary: str = "cmtestboundary"
) -> tuple[bytes, str]:
    """Raw multipart body, so filenames can contain bytes httpx would refuse."""
    b = boundary.encode()
    body = (
        b"--" + b + b"\r\n"
        b'Content-Disposition: form-data; name="file"; filename="' + filename_bytes + b'"\r\n'
        b"Content-Type: application/octet-stream\r\n\r\n" + content + b"\r\n"
        b"--" + b + b"--\r\n"
    )
    return body, f"multipart/form-data; boundary={boundary}"


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_text_pdf(pages: list[list[str]]) -> bytes:
    """PDF with one text line per entry, top to bottom, per page (Helvetica, latin-1)."""
    writer = PdfWriter()
    for lines in pages:
        page = writer.add_blank_page(width=612, height=792)
        ops = ["BT", "/F1 10 Tf", "14 TL", "50 750 Td"]
        for line in lines:
            ops.append(f"({_escape_pdf_text(line)}) Tj T*")
        ops.append("ET")
        content = DecodedStreamObject()
        content.set_data("\n".join(ops).encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(content)
        page[NameObject("/Resources")] = _font_resources()
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def make_text_image(
    lines: list[str], *, noise: float = 0.0, seed: int = 7, rotate: float = 0.0
) -> bytes:
    """A page image with real text (scan-like when noise/rotation > 0), as PNG bytes."""
    import random

    from PIL import ImageDraw, ImageFilter, ImageFont

    width, line_h = 1240, 46
    img = Image.new("L", (width, 120 + line_h * len(lines)), color=255)
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=30)
    for i, line in enumerate(lines):
        draw.text((60, 60 + i * line_h), line, fill=0, font=font)
    if rotate:
        img = img.rotate(rotate, expand=True, fillcolor=255)
    if noise > 0:
        rng = random.Random(seed)  # noqa: S311 - deterministic test noise
        px = img.load()
        assert px is not None
        for _ in range(int(img.width * img.height * noise)):
            x, y = rng.randrange(img.width), rng.randrange(img.height)
            px[x, y] = 0 if rng.random() < 0.5 else 255
        img = img.filter(ImageFilter.GaussianBlur(radius=0.6))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


def make_scanned_pdf(pages: list[list[str]], *, noise: float = 0.0) -> bytes:
    """A PDF whose pages are images only (no text layer), like a scan."""
    images = [
        Image.open(io.BytesIO(make_text_image(p, noise=noise, seed=i))).convert("RGB")
        for i, p in enumerate(pages)
    ]
    buf = io.BytesIO()
    images[0].save(buf, format="PDF", save_all=True, append_images=images[1:], resolution=150)
    return buf.getvalue()
