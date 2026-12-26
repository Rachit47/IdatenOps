"""Stable content hashing for duplicate detection and audit."""
from __future__ import annotations
import hashlib

def sha256_bytes(content: bytes) -> str:
    if not isinstance(content, bytes):
        raise TypeError("Document content must be bytes.")
    return hashlib.sha256(content).hexdigest()
