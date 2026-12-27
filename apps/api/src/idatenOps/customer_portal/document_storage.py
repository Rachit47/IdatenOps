"""Safe local object-storage adapter for customer document uploads.

Stores files outside web roots using backend-generated UUID keys, enforces
strict path containment against traversal/symlink escapes, writes atomically,
and verifies SHA-256 digests on read.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from idatenops.infrastructure.errors import NotFoundError, ValidationAppError

_SAFE_KEY_RE = re.compile(r"^customer_docs/[0-9a-f]{32}\.(pdf|png|jpg|jpeg)$")


class DocumentStorageAdapter(Protocol):
    def put(self, *, storage_key: str, content: bytes, expected_sha256: str) -> int: ...
    def get(self, *, storage_key: str, expected_sha256: str | None = None) -> bytes: ...
    def delete(self, *, storage_key: str) -> bool: ...


class LocalDocumentStorageAdapter:
    """Atomic, traversal-proof filesystem store for development & single-node deployments."""

    def __init__(self, root_dir: str | Path = ".data/customer_documents") -> None:
        self._root = Path(root_dir).resolve()

    def _resolve_safe_path(self, storage_key: str) -> Path:
        if not _SAFE_KEY_RE.match(storage_key):
            raise ValidationAppError(
                "Invalid document storage key.",
                error_code="invalid_storage_key",
            )
        candidate = self._root / storage_key
        if candidate.is_symlink() or any(
            parent.is_symlink()
            for parent in candidate.parents
            if parent != self._root and self._root in parent.parents
        ):
            raise ValidationAppError(
                "Symlink paths are not permitted in document storage.",
                error_code="symlink_blocked",
            )
        target = candidate.resolve()
        try:
            target.relative_to(self._root)
        except ValueError as exc:
            raise ValidationAppError(
                "Storage path escapes configured root directory.",
                error_code="path_traversal_blocked",
            ) from exc
        return target

    def put(self, *, storage_key: str, content: bytes, expected_sha256: str) -> int:
        if not content:
            raise ValidationAppError("Document content must not be empty.")
        actual = hashlib.sha256(content).hexdigest()
        if not hmac.compare_digest(actual, expected_sha256.lower()):
            raise ValidationAppError(
                "Document integrity check failed (SHA-256 mismatch).",
                error_code="document_hash_mismatch",
            )
        target = self._resolve_safe_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.with_suffix(f"{target.suffix}.{uuid4().hex}.tmp")
        try:
            with open(tmp_path, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, target)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
        return len(content)

    def get(self, *, storage_key: str, expected_sha256: str | None = None) -> bytes:
        target = self._resolve_safe_path(storage_key)
        if not target.is_file():
            raise NotFoundError("Stored document not found.")
        content = target.read_bytes()
        if expected_sha256 is not None:
            actual = hashlib.sha256(content).hexdigest()
            if not hmac.compare_digest(actual, expected_sha256.lower()):
                raise ValidationAppError(
                    "Stored document integrity verification failed.",
                    error_code="document_corrupted",
                )
        return content

    def delete(self, *, storage_key: str) -> bool:
        target = self._resolve_safe_path(storage_key)
        if not target.is_file():
            return False
        target.unlink()
        return True
