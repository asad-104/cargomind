"""Read-only page thumbnails for lists and queues (spec AC-88, ADR 0033).

Rendering runs in the existing sandbox with the same limits as page rendering. Results are
kept in a small in-memory LRU cache keyed by the document's SHA-256, page and width; nothing
is written to disk, so deleting a shipment leaves no derived image behind. The document is
looked up on every request, so a deleted document is never served from the cache.
"""

from __future__ import annotations

import base64
import threading
from collections import OrderedDict
from dataclasses import dataclass

from sqlalchemy.orm import Session

from cargomind.adapters.storage.local import LocalStorage
from cargomind.adapters.uploads.sandbox import run_sandboxed
from cargomind.config import Settings
from cargomind.db.enums import DetectedFileType
from cargomind.db.models import Document
from cargomind.services.errors import AppError, NotFoundError

#: Rendered width in pixels (displayed at up to half that size, so sharp on 2x screens).
THUMBNAIL_WIDTH = 320
#: Cache budget: about 100 thumbnails of typical size.
CACHE_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class Thumbnail:
    png: bytes
    etag: str


class _Lru:
    def __init__(self, budget: int) -> None:
        self.budget = budget
        self.used = 0
        self.items: OrderedDict[str, Thumbnail] = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key: str) -> Thumbnail | None:
        with self.lock:
            item = self.items.get(key)
            if item is not None:
                self.items.move_to_end(key)
            return item

    def put(self, key: str, item: Thumbnail) -> None:
        with self.lock:
            if key in self.items:
                return
            self.items[key] = item
            self.used += len(item.png)
            while self.used > self.budget and self.items:
                _, old = self.items.popitem(last=False)
                self.used -= len(old.png)


CACHE = _Lru(CACHE_BYTES)


class ThumbnailUnavailableError(AppError):
    status_code = 422
    code = "thumbnail_unavailable"


def page_thumbnail(
    session: Session, storage: LocalStorage, settings: Settings, document_id: str, page: int
) -> Thumbnail:
    doc = session.get(Document, document_id)
    if doc is None:
        raise NotFoundError("Document not found")
    pages = doc.page_count or 1
    if page < 1 or page > pages:
        raise NotFoundError("Page not found", code="page_not_found")
    key = f"{doc.sha256}:{page}:{THUMBNAIL_WIDTH}"
    cached = CACHE.get(key)
    if cached is not None:
        return cached
    path = storage.path_for(doc.stored_name)
    if not path.exists():
        raise NotFoundError("Document file not found", code="file_missing")
    outcome = run_sandboxed(
        "cargomind.services.thumbnail_render:render_thumbnail",
        {
            "path": str(path),
            "kind": "pdf" if doc.detected_type == DetectedFileType.pdf else "image",
            "page_index": page - 1,
            "width": THUMBNAIL_WIDTH,
            "max_pixels": settings.max_image_pixels,
        },
        timeout_seconds=settings.pdf_parse_timeout_seconds,
        memory_mb=settings.pdf_parse_memory_mb,
    )
    result = outcome.result or {}
    if outcome.status != "ok" or result.get("status") != "ok":
        raise ThumbnailUnavailableError("The page could not be rendered as a thumbnail")
    thumb = Thumbnail(base64.b64decode(str(result["png_b64"])), f'"{key}"')
    CACHE.put(key, thumb)
    return thumb
