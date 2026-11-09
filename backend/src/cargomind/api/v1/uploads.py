"""Streaming multipart upload parsing.

The request body is parsed incrementally with python-multipart; the file part
is written to a temp file as it arrives, and the size cap is enforced on every
chunk (spec AC-03), so the body is never buffered in memory.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from python_multipart.multipart import MultipartParser, parse_options_header
from starlette.requests import Request

from cargomind.services.errors import PayloadTooLargeError, UnprocessableError
from cargomind.services.ingestion import UploadSink

FILE_FIELD = "file"
# Allowance for multipart boundaries and part headers on top of the file cap.
ENVELOPE_BYTES = 64 * 1024
MAX_OTHER_FIELD_BYTES = 4 * 1024


@dataclass
class _PartState:
    header_field: bytearray = field(default_factory=bytearray)
    header_value: bytearray = field(default_factory=bytearray)
    headers: dict[str, bytes] = field(default_factory=dict)
    is_file: bool = False
    other_bytes: int = 0


@dataclass
class ParsedUpload:
    filename: str | None
    file_parts: int


def _boundary(request: Request) -> bytes:
    content_type, params = parse_options_header(request.headers.get("content-type", ""))
    if content_type != b"multipart/form-data" or b"boundary" not in params:
        raise UnprocessableError(
            "Expected multipart/form-data with a 'file' part", code="invalid_upload"
        )
    return params[b"boundary"]


async def stream_upload(request: Request, sink: UploadSink, max_file_bytes: int) -> ParsedUpload:
    declared = request.headers.get("content-length")
    if (
        declared is not None
        and declared.isdigit()
        and int(declared) > max_file_bytes + ENVELOPE_BYTES
    ):
        raise PayloadTooLargeError(f"File exceeds the upload limit of {max_file_bytes} bytes")

    state = _PartState()
    result = ParsedUpload(filename=None, file_parts=0)
    errors: list[Exception] = []

    def on_part_begin() -> None:
        state.headers.clear()
        state.is_file = False
        state.other_bytes = 0

    def on_header_field(data: bytes, start: int, end: int) -> None:
        state.header_field.extend(data[start:end])

    def on_header_value(data: bytes, start: int, end: int) -> None:
        state.header_value.extend(data[start:end])

    def on_header_end() -> None:
        state.headers[state.header_field.decode("latin-1").lower()] = bytes(state.header_value)
        state.header_field.clear()
        state.header_value.clear()

    def on_headers_finished() -> None:
        _, params = parse_options_header(state.headers.get("content-disposition", b""))
        name = params.get(b"name", b"").decode("utf-8", "replace")
        if name == FILE_FIELD and b"filename" in params:
            state.is_file = True
            result.file_parts += 1
            if result.file_parts == 1:
                result.filename = params[b"filename"].decode("utf-8", "replace")

    def on_part_data(data: bytes, start: int, end: int) -> None:
        if errors:
            return
        if state.is_file and result.file_parts == 1:
            try:
                sink.write(data[start:end])
            except Exception as exc:  # noqa: BLE001 - re-raised after parsing stops
                errors.append(exc)
        elif not state.is_file:
            state.other_bytes += end - start
            if state.other_bytes > MAX_OTHER_FIELD_BYTES:
                errors.append(UnprocessableError("Form field too large", code="invalid_upload"))

    parser = MultipartParser(
        _boundary(request),
        {
            "on_part_begin": on_part_begin,
            "on_header_field": on_header_field,
            "on_header_value": on_header_value,
            "on_header_end": on_header_end,
            "on_headers_finished": on_headers_finished,
            "on_part_data": on_part_data,
        },
    )
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > max_file_bytes + ENVELOPE_BYTES:
            raise PayloadTooLargeError(f"File exceeds the upload limit of {max_file_bytes} bytes")
        try:
            parser.write(chunk)
        except Exception as exc:
            raise UnprocessableError("Malformed multipart body", code="invalid_upload") from exc
        if errors:
            raise errors[0]
    parser.finalize()
    if errors:
        raise errors[0]
    if result.file_parts == 0:
        raise UnprocessableError("Missing 'file' part", code="invalid_upload")
    if result.file_parts > 1:
        raise UnprocessableError("Exactly one file per upload", code="invalid_upload")
    return result
