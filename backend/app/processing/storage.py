"""Local file storage abstraction with path-traversal containment (D10).

Stores immutable uploaded datasets under ``<DATA_DIR>/uploads/org_<id>/<uuid>.<ext>``
and stages uploads inside ``<DATA_DIR>/tmp/``. S3-compatible storage can replace
this adapter behind the same interface in a future release.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import ErrorCode, ValidationAppError

logger = logging.getLogger(__name__)

_SAFE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_./-]*$")
_CHUNK_SIZE = 1024 * 1024  # 1 MiB


class StoragePathError(ValueError):
    """Raised when a storage key attempts to escape ``DATA_DIR``."""


@dataclass(frozen=True, slots=True)
class StoredFileInfo:
    storage_key: str
    absolute_path: Path
    size_bytes: int
    sha256_hex: str


def compute_file_sha256(path: Path) -> str:
    """Stream-compute the lowercase hex SHA-256 digest of a file."""

    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


class LocalFileStorage:
    """Filesystem storage rooted at ``root_dir`` with strict containment checks."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir).resolve()

    @property
    def tmp_dir(self) -> Path:
        return self.root_dir / "tmp"

    def ensure_dirs(self) -> None:
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        (self.root_dir / "uploads").mkdir(parents=True, exist_ok=True)

    def resolve_key(self, storage_key: str) -> Path:
        """Validate and resolve a relative storage key inside ``root_dir``."""

        if not storage_key or "\x00" in storage_key or "\\" in storage_key:
            raise StoragePathError("Invalid storage key.")
        if storage_key.startswith("/") or ".." in storage_key.split("/"):
            raise StoragePathError("Storage key escapes storage root.")
        if not _SAFE_KEY_RE.match(storage_key):
            raise StoragePathError("Storage key contains disallowed characters.")

        candidate = (self.root_dir / storage_key).resolve()
        try:
            candidate.relative_to(self.root_dir)
        except ValueError as exc:
            raise StoragePathError("Resolved path escapes storage root.") from exc
        return candidate

    def create_temp_path(self, suffix: str = ".tmp") -> Path:
        """Allocate a unique temporary file path under ``DATA_DIR/tmp``."""

        self.ensure_dirs()
        return self.tmp_dir / f"{uuid.uuid4().hex}{suffix}"

    def make_dataset_storage_key(self, organization_id: int, file_format: str) -> str:
        """Generate a UUID-based immutable key under ``uploads/org_<id>/``."""

        if organization_id <= 0:
            raise ValueError("organization_id must be positive.")
        if file_format not in {"csv", "xlsx"}:
            raise ValidationAppError(
                "Unsupported file format.",
                code=ErrorCode.DATASET_VALIDATION_FAILED,
            )
        return f"uploads/org_{organization_id}/{uuid.uuid4()}.{file_format}"

    def commit_temp_file(self, temp_path: Path, storage_key: str) -> Path:
        """Atomically move a validated temp file into its permanent key location."""

        dest = self.resolve_key(storage_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(temp_path, dest)
        return dest

    def safe_delete(self, path: Path) -> bool:
        """Best-effort delete for temp/cleanup files; never raises."""

        try:
            if path.exists():
                path.unlink()
                return True
        except OSError:
            logger.warning("Failed to delete temporary file", extra={"path_name": path.name})
        return False

    def delete_key_best_effort(self, storage_key: str) -> bool:
        """Delete a stored object after DB commit; logs an orphan warning on failure."""

        try:
            target = self.resolve_key(storage_key)
            if target.exists():
                target.unlink()
                return True
            return False
        except (OSError, StoragePathError) as exc:
            logger.error(
                "Orphaned stored file could not be removed after DB commit",
                extra={"storage_key": storage_key, "error_type": type(exc).__name__},
            )
            return False

    def exists(self, storage_key: str) -> bool:
        try:
            return self.resolve_key(storage_key).is_file()
        except StoragePathError:
            return False
