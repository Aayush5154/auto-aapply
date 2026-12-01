"""Blob storage abstraction. Local filesystem now, S3-compatible later."""

from __future__ import annotations

import shutil
from pathlib import Path

from app.core.config import settings


class LocalBlobStore:
    """Stores files outside the web root under opaque, user-scoped keys."""

    def __init__(self, root: Path | None = None):
        self.root = (root or settings.storage_path).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        # Keys are generated server-side (uuid based); still refuse traversal.
        if key.startswith("/") or ".." in key.split("/"):
            raise ValueError("invalid storage key")
        path = (self.root / key).resolve()
        if not str(path).startswith(str(self.root)):
            raise ValueError("invalid storage key")
        return path

    def write(self, key: str, data: bytes) -> str:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def read(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._resolve(key).is_file()

    def size(self, key: str) -> int:
        return self._resolve(key).stat().st_size

    def delete(self, key: str) -> None:
        path = self._resolve(key)
        if path.is_file():
            path.unlink()

    def delete_prefix(self, prefix: str) -> None:
        path = self._resolve(prefix)
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)

    def local_path(self, key: str) -> Path:
        return self._resolve(key)


blob_store = LocalBlobStore()
