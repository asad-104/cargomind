"""Local file storage under DATA_DIR (ADR 0016).

Stored names are server-generated UUIDs plus an extension derived from the
detected type. User-supplied filenames never influence any path (spec AC-07).
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from typing import BinaryIO

_STORED_NAME = re.compile(r"^[0-9a-f]{32}\.(pdf|png|jpeg)$")
_TEMP_NAME = re.compile(r"^[0-9a-f]{32}\.part$")


class StorageError(Exception):
    pass


class LocalStorage:
    def __init__(self, uploads_dir: Path, tmp_dir: Path) -> None:
        self.uploads_dir = uploads_dir.resolve()
        self.tmp_dir = tmp_dir.resolve()

    def ensure_dirs(self) -> None:
        for directory in (self.uploads_dir, self.tmp_dir):
            directory.mkdir(parents=True, exist_ok=True)
            os.chmod(directory, 0o700)

    def open_temp(self) -> tuple[Path, BinaryIO]:
        self.ensure_dirs()
        path = self.tmp_dir / f"{uuid.uuid4().hex}.part"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        return path, os.fdopen(fd, "wb")

    def discard_temp(self, temp_path: Path) -> None:
        self._check_temp(temp_path)
        temp_path.unlink(missing_ok=True)

    def commit(self, temp_path: Path, extension: str) -> str:
        """Move a finished temp file into the uploads directory; returns the stored name."""
        self._check_temp(temp_path)
        stored_name = f"{uuid.uuid4().hex}.{extension}"
        target = self.path_for(stored_name)
        os.replace(temp_path, target)
        os.chmod(target, 0o600)
        return stored_name

    def path_for(self, stored_name: str) -> Path:
        if not _STORED_NAME.fullmatch(stored_name):
            raise StorageError("invalid stored name")
        path = (self.uploads_dir / stored_name).resolve()
        if path.parent != self.uploads_dir:
            raise StorageError("path escapes storage root")
        return path

    def delete(self, stored_name: str) -> None:
        self.path_for(stored_name).unlink(missing_ok=True)

    def _check_temp(self, temp_path: Path) -> None:
        resolved = temp_path.resolve()
        if resolved.parent != self.tmp_dir or not _TEMP_NAME.fullmatch(resolved.name):
            raise StorageError("invalid temp path")
