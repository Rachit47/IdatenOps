"""Unit and security tests for LocalDocumentStorageAdapter."""

from __future__ import annotations

import hashlib
from uuid import uuid4

import pytest

from idatenops.customer_portal.document_storage import LocalDocumentStorageAdapter
from idatenops.infrastructure.errors import NotFoundError, ValidationAppError


def test_local_document_storage_roundtrip_integrity_and_traversal_blocking(tmp_path):
    store = LocalDocumentStorageAdapter(root_dir=tmp_path)
    content = b"%PDF-1.4 sample customer id"
    digest = hashlib.sha256(content).hexdigest()
    key = f"customer_docs/{uuid4().hex}.pdf"

    # Hash mismatch rejected
    with pytest.raises(ValidationAppError, match="SHA-256 mismatch"):
        store.put(storage_key=key, content=content, expected_sha256="0" * 64)

    # Valid atomic write & integrity-checked read
    assert store.put(storage_key=key, content=content, expected_sha256=digest) == len(content)
    assert store.get(storage_key=key, expected_sha256=digest) == content

    # Path traversal / invalid keys strictly rejected
    for bad_key in (
        "../outside.pdf",
        "customer_docs/../../evil.pdf",
        "customer_docs/not-a-uuid.exe",
        "/etc/passwd",
    ):
        with pytest.raises(ValidationAppError, match="Invalid document storage key"):
            store.get(storage_key=bad_key)

    # Delete and missing check
    assert store.delete(storage_key=key) is True
    assert store.delete(storage_key=key) is False
    with pytest.raises(NotFoundError):
        store.get(storage_key=key)
