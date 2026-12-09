"""A generated corpus of malformed and hostile upload files (Phase 6, threat model §5).

Every file is built in code from fixed seeds, so the corpus is reproducible and nothing
binary is committed. Each case names what it attacks and the outcomes the upload path may
give it: rejected at upload (HTTP 413, 415 or 422), stored as `failed` with a reason, or
accepted and then processed or failed by the worker. A crash, a hang, an HTTP 500 or a file
outside the storage root is never an allowed outcome.
"""

from __future__ import annotations

import io
import random
import struct
import zlib
from dataclasses import dataclass

from PIL import Image

from tests.helpers.files import make_flate_bomb_pdf, make_jpeg, make_png, make_text_pdf

# Outcomes: "rejected:<code>" (HTTP error at upload), "failed:<reason>" (stored as failed at
# upload), "worker" (accepted, then settled by the worker as processed or failed).
Outcome = str


@dataclass(frozen=True)
class HostileCase:
    id: str
    attack: str
    content: bytes
    filename: str
    content_type: str
    allowed: frozenset[Outcome]


def raw_pdf(objects: list[bytes], root: int = 1, header: bytes = b"%PDF-1.7\n") -> bytes:
    """A PDF from raw object bodies (object n = objects[n-1]) with a correct xref table."""
    out = io.BytesIO()
    out.write(header + b"%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root %d 0 R >>\n" % (len(objects) + 1, root))
    out.write(b"startxref\n%d\n%%%%EOF\n" % xref)
    return out.getvalue()


def _stream(data: bytes, extra: bytes = b"") -> bytes:
    return b"<< /Length %d %s >>\nstream\n" % (len(data), extra) + data + b"\nendstream"


def _page_pdf(page_extra: bytes = b"", extra_objects: list[bytes] | None = None) -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] " + page_extra + b" >>",
    ]
    return raw_pdf(objects + (extra_objects or []))


def nested_array_pdf(depth: int) -> bytes:
    return _page_pdf(b"/Nested " + b"[" * depth + b"]" * depth)


def nested_dict_pdf(depth: int) -> bytes:
    return _page_pdf(b"/Nested " + b"<< /A " * depth + b"0" + b" >>" * depth)


def cyclic_page_tree_pdf() -> bytes:
    # The page tree's /Kids contains the tree itself.
    return raw_pdf(
        [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [2 0 R] /Count 1 >>"]
    )


def deep_page_tree_pdf(depth: int) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    for level in range(depth):
        number = level + 2
        objects.append(b"<< /Type /Pages /Kids [%d 0 R] /Count 1 >>" % (number + 1))
    leaf_parent = depth + 1
    objects.append(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] >>" % leaf_parent)
    return raw_pdf(objects)


def self_referencing_object_pdf() -> bytes:
    # A dictionary whose value is a reference to itself, and a /Contents that points back.
    return _page_pdf(b"/Loop 4 0 R /Contents 4 0 R", [b"<< /Self 4 0 R /Next 4 0 R >>"])


def lying_page_count_pdf() -> bytes:
    return raw_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1000000 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>",
        ]
    )


def double_flate_bomb_pdf(decompressed: int) -> bytes:
    data = zlib.compress(zlib.compress(b"\x00" * decompressed, 9), 9)
    return _page_pdf(b"/Contents 4 0 R", [_stream(data, b"/Filter [/FlateDecode /FlateDecode]")])


def many_streams_pdf(pages: int, per_page: int) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    kids = b" ".join(b"%d 0 R" % (3 + 2 * i) for i in range(pages))
    objects.append(b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, pages))
    for i in range(pages):
        content = 4 + 2 * i
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R >>" % content
        )
        objects.append(_stream(zlib.compress(b" " * per_page, 9), b"/Filter /FlateDecode"))
    return raw_pdf(objects)


def image_xobject_bomb_pdf(side: int) -> bytes:
    """A page whose only content is a huge flate-compressed image (no text layer)."""
    pixels = zlib.compress(b"\x00" * (side * side // 8), 9)
    image = _stream(
        pixels,
        b"/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
        b"/BitsPerComponent 1 /Filter /FlateDecode" % (side, side),
    )
    draw = _stream(b"q 612 0 0 792 0 0 cm /Im0 Do Q")
    return _page_pdf(b"/Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R", [image, draw])


def active_content_pdf() -> bytes:
    """JavaScript /OpenAction, a launch action and an embedded file: never executed."""
    text = _stream(b"BT /F1 12 Tf 72 720 Td (Synthetic page with active content) Tj ET")
    js = b"<< /Type /Action /S /JavaScript /JS (app.alert\\('x'\\);) >>"
    launch = b"<< /Type /Action /S /Launch /F (calc.exe) >>"
    embedded = _stream(b"MZ fake executable bytes", b"/Type /EmbeddedFile")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R /OpenAction 5 0 R /AA << /WC 6 0 R >> "
        b"/Names << /EmbeddedFiles << /Names [(run.exe) << /Type /Filespec /F (run.exe) "
        b"/EF << /F 7 0 R >> >>] >> >> >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 "
        b"/BaseFont /Helvetica >> >> >> >>",
        text,
        js,
        launch,
        embedded,
    ]
    return raw_pdf(objects)


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png_declaring(width: int, height: int) -> bytes:
    """A PNG header that declares huge dimensions over a tiny body."""
    ihdr = struct.pack(">IIBBBBB", width, height, 1, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(b"\x00" * 64))
        + _png_chunk(b"IEND", b"")
    )


def png_inflate_bomb(side: int) -> bytes:
    """Dimensions within the limit, but an IDAT that inflates far beyond its size."""
    img = Image.new("1", (side, side), color=0)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def jpeg_declaring(width: int, height: int) -> bytes:
    data = bytearray(make_jpeg(32, 16))
    sof = data.find(b"\xff\xc0")
    assert sof > 0
    data[sof + 5 : sof + 7] = struct.pack(">H", height)
    data[sof + 7 : sof + 9] = struct.pack(">H", width)
    return bytes(data)


def bit_flipped(content: bytes, seed: int, flips: int) -> bytes:
    rng = random.Random(seed)  # noqa: S311 - seeded, reproducible test corpus
    data = bytearray(content)
    for _ in range(flips):
        i = rng.randrange(16, len(data))  # keep the signature so it reaches the parser
        data[i] ^= 1 << rng.randrange(8)
    return bytes(data)


TEXT_PDF = make_text_pdf([["Commercial Invoice", "Invoice No: HOSTILE-1", "Currency: EUR"]])
PDF = "application/pdf"
REJECT_TYPE = frozenset({"rejected:unsupported_media_type"})
WORKER_OR_UNREADABLE = frozenset({"worker", "failed:unreadable_pdf", "failed:parse_crashed"})
UNREADABLE = frozenset({"failed:unreadable_pdf", "failed:parse_crashed"})
BOMB = frozenset(
    {"failed:decompression_limit_exceeded", "failed:parse_memory_exceeded", "failed:unreadable_pdf"}
)


def corpus() -> list[HostileCase]:
    png = make_png(64, 32)
    jpeg = make_jpeg(64, 32)
    cases = [
        # --- Truncated and corrupt PDFs ---
        HostileCase("pdf-header-only", "truncated", b"%PDF-1.7\n", "a.pdf", PDF, UNREADABLE),
        *(
            HostileCase(
                f"pdf-truncated-{pct}pct",
                "truncated",
                TEXT_PDF[: len(TEXT_PDF) * pct // 100],
                "t.pdf",
                PDF,
                WORKER_OR_UNREADABLE,
            )
            for pct in (10, 50, 90)
        ),
        *(
            HostileCase(
                f"pdf-bitflip-seed{seed}",
                "corrupt",
                bit_flipped(TEXT_PDF, seed, 40),
                "c.pdf",
                PDF,
                WORKER_OR_UNREADABLE,
            )
            for seed in range(6)
        ),
        HostileCase(
            "pdf-garbage-body",
            "corrupt",
            b"%PDF-1.7\n" + random.Random(7).randbytes(20_000),  # noqa: S311 - seeded corpus
            "g.pdf",
            PDF,
            UNREADABLE,
        ),
        HostileCase(
            "pdf-bad-startxref",
            "corrupt",
            TEXT_PDF.replace(b"startxref", b"startxref\n999999999\n%", 1),
            "x.pdf",
            PDF,
            WORKER_OR_UNREADABLE,
        ),
        HostileCase(
            "pdf-html-polyglot",
            "corrupt",
            b"%PDF-1.7\n<html><script>alert(1)</script></html>\n",
            "p.pdf",
            PDF,
            UNREADABLE,
        ),
        # --- Wrong magic bytes, whatever the name or declared type (AC-01, AC-02) ---
        HostileCase("empty-file", "magic", b"", "e.pdf", PDF, frozenset({"rejected:empty_file"})),
        HostileCase("windows-exe", "magic", b"MZ\x90\x00" + bytes(200), "x.pdf", PDF, REJECT_TYPE),
        HostileCase(
            "elf-binary", "magic", b"\x7fELF" + bytes(200), "x.png", "image/png", REJECT_TYPE
        ),
        HostileCase("zip-archive", "magic", b"PK\x03\x04" + bytes(200), "x.pdf", PDF, REJECT_TYPE),
        HostileCase(
            "html-page", "magic", b"<!doctype html><script>1</script>", "x.pdf", PDF, REJECT_TYPE
        ),
        HostileCase(
            "svg-image",
            "magic",
            b"<svg xmlns='http://www.w3.org/2000/svg'/>",
            "x.png",
            "image/png",
            REJECT_TYPE,
        ),
        HostileCase(
            "gif-image", "magic", b"GIF89a" + bytes(100), "x.png", "image/png", REJECT_TYPE
        ),
        HostileCase("pdf-leading-space", "magic", b" " + TEXT_PDF, "x.pdf", PDF, REJECT_TYPE),
        HostileCase("pdf-signature-cut", "magic", b"%PDF", "x.pdf", PDF, REJECT_TYPE),
        HostileCase(
            "png-signature-cut", "magic", b"\x89PNG\r\n", "x.png", "image/png", REJECT_TYPE
        ),
        HostileCase("png-named-pdf", "magic", png, "invoice.pdf", PDF, frozenset({"worker"})),
        # --- Oversized and hostile images (AC-05) ---
        HostileCase(
            "png-declares-100k-square",
            "oversized image",
            png_declaring(100_000, 100_000),
            "big.png",
            "image/png",
            frozenset({"rejected:too_many_pixels"}),
        ),
        HostileCase(
            "png-declares-zero-size",
            "corrupt image",
            png_declaring(0, 0),
            "zero.png",
            "image/png",
            frozenset({"rejected:unreadable_image"}),
        ),
        HostileCase(
            "jpeg-declares-65k-square",
            "oversized image",
            jpeg_declaring(65_000, 65_000),
            "big.jpg",
            "image/jpeg",
            frozenset({"rejected:too_many_pixels"}),
        ),
        HostileCase(
            "png-inflate-bomb-at-limit",
            "decompression bomb",
            png_inflate_bomb(1000),
            "bomb.png",
            "image/png",
            frozenset({"worker"}),
        ),
        HostileCase(
            "png-truncated",
            "truncated image",
            png[: len(png) // 2],
            "half.png",
            "image/png",
            frozenset({"rejected:unreadable_image", "worker"}),
        ),
        HostileCase(
            "png-bad-crc",
            "corrupt image",
            bit_flipped(png, 3, 6),
            "crc.png",
            "image/png",
            frozenset({"rejected:unreadable_image", "worker"}),
        ),
        HostileCase(
            "jpeg-truncated",
            "truncated image",
            jpeg[: len(jpeg) // 2],
            "half.jpg",
            "image/jpeg",
            frozenset({"rejected:unreadable_image", "worker"}),
        ),
        # --- Deeply nested and cyclic PDF objects ---
        HostileCase(
            "pdf-nested-arrays-100k",
            "nesting",
            nested_array_pdf(100_000),
            "n.pdf",
            PDF,
            WORKER_OR_UNREADABLE,
        ),
        HostileCase(
            "pdf-nested-dicts-20k",
            "nesting",
            nested_dict_pdf(20_000),
            "d.pdf",
            PDF,
            WORKER_OR_UNREADABLE,
        ),
        HostileCase(
            "pdf-cyclic-page-tree", "nesting", cyclic_page_tree_pdf(), "cy.pdf", PDF, UNREADABLE
        ),
        HostileCase(
            "pdf-deep-page-tree-3000",
            "nesting",
            deep_page_tree_pdf(3_000),
            "deep.pdf",
            PDF,
            WORKER_OR_UNREADABLE,
        ),
        HostileCase(
            "pdf-self-reference",
            "nesting",
            self_referencing_object_pdf(),
            "self.pdf",
            PDF,
            WORKER_OR_UNREADABLE,
        ),
        HostileCase(
            "pdf-lying-page-count",
            "corrupt",
            lying_page_count_pdf(),
            "count.pdf",
            PDF,
            WORKER_OR_UNREADABLE | {"rejected:too_many_pages"},
        ),
        # --- Zip-bomb-like compressed streams (AC-06) ---
        HostileCase(
            "pdf-flate-bomb",
            "compression bomb",
            make_flate_bomb_pdf(50_000_000),
            "b.pdf",
            PDF,
            BOMB,
        ),
        HostileCase(
            "pdf-double-flate-bomb",
            "compression bomb",
            double_flate_bomb_pdf(50_000_000),
            "bb.pdf",
            PDF,
            BOMB,
        ),
        HostileCase(
            "pdf-many-streams-over-limit",
            "compression bomb",
            many_streams_pdf(5, 600_000),
            "many.pdf",
            PDF,
            BOMB,
        ),
        HostileCase(
            "pdf-image-xobject-bomb",
            "compression bomb",
            image_xobject_bomb_pdf(20_000),
            "img.pdf",
            PDF,
            WORKER_OR_UNREADABLE | BOMB,
        ),
        # --- Active content: stored, never executed or extracted ---
        HostileCase(
            "pdf-javascript-launch-embedded",
            "active content",
            active_content_pdf(),
            "active.pdf",
            PDF,
            frozenset({"worker"}),
        ),
    ]
    # --- Path-traversal and hostile names on valid content (AC-07) ---
    for i, name in enumerate(
        [
            "../../../../etc/passwd.pdf",
            "..\\..\\windows\\win.ini.pdf",
            "/abs/olute.pdf",
            "con.pdf",
            "a" * 5000 + ".pdf",
            "‮evil‭fdp.pdf",
            "%2e%2e%2fencoded.pdf",
        ]
    ):
        cases.append(
            HostileCase(
                f"name-{i}",
                "path traversal",
                make_text_pdf([[f"Synthetic name case {i}"]]),
                name,
                PDF,
                # A 5,000-character name exceeds the multipart header limit: rejected (422).
                frozenset(
                    {"worker", "rejected:invalid_upload"} if len(name) > 1000 else {"worker"}
                ),
            )
        )
    return cases
