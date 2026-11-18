"""Read-only page thumbnails (AC-88): sandboxed rendering, bounded cache, no disk copies."""

from __future__ import annotations

import io
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from cargomind.adapters.uploads import sandbox
from cargomind.services import thumbnails
from tests.conftest import assert_error_shape, create_shipment, upload
from tests.helpers.files import make_png, make_text_pdf

pytestmark = pytest.mark.api


@pytest.fixture(autouse=True)
def _empty_cache() -> None:
    thumbnails.CACHE.items.clear()
    thumbnails.CACHE.used = 0


def _doc(client: TestClient, content: bytes, name: str, media: str) -> str:
    sid = create_shipment(client)
    response = upload(client, sid, content, name, media)
    assert response.status_code in (201, 202), response.text
    return str(response.json()["id"])


def _image(response: Any) -> Image.Image:
    assert response.headers["content-type"] == "image/png"
    return Image.open(io.BytesIO(response.content))


def test_pdf_page_thumbnail_is_a_small_png_with_cache_headers(client: TestClient) -> None:
    doc = _doc(client, make_text_pdf([["PACKING LIST"], ["Page two"]]), "p.pdf", "application/pdf")
    first = client.get(f"/api/v1/documents/{doc}/pages/1/thumbnail")
    assert first.status_code == 200, first.text
    image = _image(first)
    assert image.width == thumbnails.THUMBNAIL_WIDTH
    assert image.height > image.width  # portrait page, aspect kept
    assert first.headers["x-content-type-options"] == "nosniff"
    assert "private" in first.headers["cache-control"]
    etag = first.headers["etag"]
    again = client.get(
        f"/api/v1/documents/{doc}/pages/1/thumbnail", headers={"If-None-Match": etag}
    )
    assert again.status_code == 304 and again.content == b""
    assert client.get(f"/api/v1/documents/{doc}/pages/2/thumbnail").status_code == 200


def test_cache_hits_do_not_render_again(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = _doc(client, make_text_pdf([["INVOICE"]]), "i.pdf", "application/pdf")
    calls: list[str] = []
    real = sandbox.run_sandboxed

    def counting(*args: Any, **kwargs: Any) -> Any:
        calls.append(str(args[0]))
        return real(*args, **kwargs)

    monkeypatch.setattr("cargomind.services.thumbnails.run_sandboxed", counting)
    for _ in range(3):
        assert client.get(f"/api/v1/documents/{doc}/pages/1/thumbnail").status_code == 200
    assert calls == ["cargomind.services.thumbnail_render:render_thumbnail"]


def test_image_upload_thumbnail_is_scaled_down(client: TestClient) -> None:
    doc = _doc(client, make_png(800, 600), "scan.png", "image/png")
    response = client.get(f"/api/v1/documents/{doc}/pages/1/thumbnail")
    assert response.status_code == 200, response.text
    image = _image(response)
    assert image.width == thumbnails.THUMBNAIL_WIDTH and image.height == 240


def test_missing_document_and_pages_are_404(client: TestClient) -> None:
    doc = _doc(client, make_text_pdf([["INVOICE"]]), "i.pdf", "application/pdf")
    for page in (0, 2):
        assert_error_shape(
            client.get(f"/api/v1/documents/{doc}/pages/{page}/thumbnail"), 404, "page_not_found"
        )
    assert_error_shape(client.get(f"/api/v1/documents/{'f' * 32}/pages/1/thumbnail"), 404)
    assert_error_shape(client.get(f"/api/v1/documents/{doc}/pages/x/thumbnail"), 422)


def test_deleted_document_is_never_served_from_the_cache(client: TestClient) -> None:
    sid = create_shipment(client)
    doc = upload(client, sid, make_text_pdf([["INVOICE"]]), "i.pdf", "application/pdf").json()["id"]
    assert client.get(f"/api/v1/documents/{doc}/pages/1/thumbnail").status_code == 200
    assert thumbnails.CACHE.items  # cached in memory only
    assert client.delete(f"/api/v1/shipments/{sid}").status_code == 200
    assert_error_shape(client.get(f"/api/v1/documents/{doc}/pages/1/thumbnail"), 404)


def test_cache_is_bounded() -> None:
    lru = thumbnails._Lru(budget=10)
    for i in range(5):
        lru.put(str(i), thumbnails.Thumbnail(b"x" * 4, str(i)))
    assert lru.used <= 10 and list(lru.items) == ["3", "4"]


def test_thumbnail_route_is_read_only(client: TestClient) -> None:
    for method in ("POST", "PUT", "DELETE"):
        response = client.request(method, f"/api/v1/documents/{'f' * 32}/pages/1/thumbnail")
        assert response.status_code == 405
