"""File storage abstraction (Phase 22, spec §39).

Generated exports must never live in PostgreSQL. This module is the single
place that knows WHERE files go: `LocalFileStorage` keeps them under
`settings.export_storage_dir` (development default `storage/exports/`); an
object-storage implementation (S3/GCS/...) can slot in later behind the same
protocol without touching any caller. Credentials, when an object backend is
added, come exclusively from environment variables — never hard-coded.

Paths are ALWAYS storage-relative ("exports/<name>.pdf" or just "<name>.pdf");
the implementation resolves them inside its root and refuses to escape it.
"""

import logging
from pathlib import Path

from app.config import get_settings

logger = logging.getLogger(__name__)


class FileStorage:
    """Minimal storage contract for generated report files."""

    def save(self, relative_path: str, data: bytes) -> str:
        """Persists bytes and returns the storage-relative path."""
        raise NotImplementedError

    def read(self, relative_path: str) -> bytes:
        """Returns the file's bytes; raises FileNotFoundError if absent."""
        raise NotImplementedError

    def exists(self, relative_path: str) -> bool:
        raise NotImplementedError

    def delete(self, relative_path: str) -> bool:
        """Best-effort delete; returns True when something was removed."""
        raise NotImplementedError


class LocalFileStorage(FileStorage):
    """Filesystem-backed storage rooted at settings.export_storage_dir."""

    def __init__(self, root: str | None = None):
        self._root = Path(root) if root else Path(get_settings().export_storage_dir)
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, relative_path: str) -> Path:
        # Refuse path traversal: the resolved path must stay inside the root.
        candidate = (self._root / relative_path).resolve()
        if self._root.resolve() not in candidate.parents and candidate != self._root.resolve():
            raise ValueError("storage path escapes the storage root")
        return candidate

    def save(self, relative_path: str, data: bytes) -> str:
        target = self._resolve(relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        logger.info("storage_file_saved path=%s bytes=%d", relative_path, len(data))
        return relative_path

    def read(self, relative_path: str) -> bytes:
        return self._resolve(relative_path).read_bytes()

    def exists(self, relative_path: str) -> bool:
        return self._resolve(relative_path).is_file()

    def delete(self, relative_path: str) -> bool:
        target = self._resolve(relative_path)
        if target.is_file():
            target.unlink()
            return True
        return False


def cleanup_expired_exports(storage: FileStorage, retention_days: int) -> int:
    """Retention-based cleanup (spec §40). Deletes export files older than the
    retention window. Callers are responsible for never passing files that are
    still required by an active share/download — the export service checks
    `export_id` references before calling this. Returns the number of files
    removed. Retention days <= 0 disables cleanup entirely."""
    if retention_days <= 0:
        return 0
    root = getattr(storage, "_root", None)
    if root is None or not Path(root).is_dir():
        return 0
    import time

    cutoff = time.time() - retention_days * 86_400
    removed = 0
    for candidate in Path(root).rglob("*"):
        if candidate.is_file() and candidate.stat().st_mtime < cutoff:
            try:
                candidate.unlink()
                removed += 1
            except OSError:  # pragma: no cover
                logger.warning("export_cleanup_failed path=%s", candidate)
    if removed:
        logger.info("export_cleanup_removed count=%d", removed)
    return removed


# Shared default instance (paths are config-derived; cheap to construct).
_default_storage: FileStorage | None = None


def get_file_storage() -> FileStorage:
    """App-level accessor so callers never construct storage directly."""
    global _default_storage
    if _default_storage is None:
        _default_storage = LocalFileStorage()
    return _default_storage



