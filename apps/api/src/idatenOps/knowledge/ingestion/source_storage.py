"""Safe local retention for original policy source files.

MySQL stores only a relative source key. The original file is stored beneath a
controlled root using its SHA-256 digest, which makes retries deterministic.
"""
from __future__ import annotations
import hashlib
import os
import re
import tempfile
from pathlib import Path

class PolicySourceStorageError(RuntimeError):
    """Raised when a policy source cannot be stored or verified safely."""

class PolicySourceStorage:
    MAX_BYTES = 20 * 1024 * 1024
    ALLOWED_SUFFIXES = {".pdf", ".md", ".markdown", ".txt", ".text"}

    def __init__(self, root: str | Path = ".data/policy_sources") -> None:
        self._root = Path(root).expanduser().resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def store(self, *, filename: str, content: bytes) -> str:
        if not filename or not filename.strip():
            raise ValueError("A source filename is required")
        if not isinstance(content, bytes) or not content:
            raise ValueError("Source content must be non-empty bytes")
        if len(content) > self.MAX_BYTES:
            raise ValueError("Source file exceeds the 20 MiB limit")
        suffix = Path(filename).suffix.lower()
        if suffix not in self.ALLOWED_SUFFIXES:
            raise ValueError("Unsupported source file type")
        digest = hashlib.sha256(content).hexdigest()
        key = f"{digest}{suffix}"
        destination = self._safe_path(key)
        if destination.exists():
            self._verify_file(destination, digest)
            return key

        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", prefix=".policy-", suffix=".tmp",
                dir=self._root, delete=False,
            ) as temporary:
                temporary.write(content)
                temporary.flush()
                os.fsync(temporary.fileno())
                temporary_path = Path(temporary.name)
            os.replace(temporary_path, destination)
            try:
                os.chmod(destination, 0o600)
            except OSError:
                pass
            self._verify_file(destination, digest)
            return key
        except Exception as exc:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
            if isinstance(exc, (ValueError, PolicySourceStorageError)):
                raise
            raise PolicySourceStorageError("Could not store the policy source file") from exc

    def read(self, relative_key: str) -> bytes:
        path = self._safe_path(relative_key)
        match = re.fullmatch(r"([a-f0-9]{64})(\.pdf|\.md|\.markdown|\.txt|\.text)", relative_key)
        if match is None:
            raise ValueError("Invalid policy source key")
        try:
            content = path.read_bytes()
        except OSError as exc:
            raise PolicySourceStorageError("Policy source file could not be read") from exc
        self._verify_bytes(content, match.group(1))
        return content

    def _safe_path(self, relative_key: str) -> Path:
        if not isinstance(relative_key, str) or not relative_key or Path(relative_key).name != relative_key:
            raise ValueError("Invalid relative policy source key")
        if ".." in relative_key or "/" in relative_key or "\\" in relative_key:
            raise ValueError("Policy source path traversal is not allowed")
        candidate = (self._root / relative_key).resolve()
        if candidate.parent != self._root:
            raise ValueError("Policy source path escapes its storage root")
        return candidate

    @staticmethod
    def _verify_bytes(content: bytes, expected_digest: str) -> None:
        actual = hashlib.sha256(content).hexdigest()
        if actual != expected_digest:
            raise PolicySourceStorageError("Policy source integrity check failed")

    def _verify_file(self, path: Path, expected_digest: str) -> None:
        self._verify_bytes(path.read_bytes(), expected_digest)
