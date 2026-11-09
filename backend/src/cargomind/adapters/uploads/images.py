"""Image inspection: dimensions are read from the header before any pixel decode (AC-05)."""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError


@dataclass(frozen=True)
class ImageInspection:
    ok: bool
    reason: str | None
    width: int | None = None
    height: int | None = None


def inspect_image(path: Path, max_pixels: int) -> ImageInspection:
    """Check dimensions and structure without decoding pixel data.

    `Image.open` is lazy (reads the header only). `verify()` checks the file
    structure without decoding the image into memory.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as img:
                width, height = img.size
                if width <= 0 or height <= 0:
                    return ImageInspection(False, "unreadable_image")
                if width * height > max_pixels:
                    return ImageInspection(False, "too_many_pixels", width, height)
                img.verify()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        return ImageInspection(False, "too_many_pixels")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        return ImageInspection(False, "unreadable_image")
    return ImageInspection(True, None, width, height)
