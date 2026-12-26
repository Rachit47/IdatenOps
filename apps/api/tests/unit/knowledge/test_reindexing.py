from __future__ import annotations

import hashlib

import pytest

from idatenops.knowledge.ingestion.models import (
    PolicyChunkForReindex,
    PolicyDocumentForReindex,
)
from idatenops.knowledge.ingestion.source_storage import PolicySourceStorage
from idatenops.knowledge.reindexing import (
    PolicyDocumentNotFoundError,
    PolicyReindexService,
    PolicySourceIntegrityError,
    PolicySourceUnavailableError,
)


class FakeEmbeddings:
    dimensions = 3

    def embed_documents(self, texts):
        return [[0.1, 0.2, 0.3] for _ in texts]

    def embed_query(self, text):
        return [0.1, 0.2, 0.3]


class FakeVectorStore:
    def __init__(self):
        self.records = []

    def upsert(self, records):
        self.records.extend(records)


class FakeRepository:
    def __init__(self, document):
        self.document = document

    def get_document_for_reindex(self, *, policy_document_id):
        if self.document.policy_document_id != policy_document_id:
            raise PolicyDocumentNotFoundError("not found")
        return self.document


def _build_fixture(tmp_path, *, digest_override=None):
    content = b"# Test Drive Policy\n\nA salesperson must check the vehicle before a test drive."
    storage = PolicySourceStorage(tmp_path / "sources")
    source_key = storage.store(filename="policy.md", content=content)
    stored_chunks = (
        PolicyChunkForReindex(
            policy_chunk_id=10,
            chunk_index=0,
            chunk_text="A salesperson must check the vehicle before a test drive.",
            section_title="Test Drive Policy",
            vector_record_id="policy-vector-10",
        ),
    )
    document = PolicyDocumentForReindex(
        policy_document_id=7,
        document_code="TD-POLICY",
        title="Test Drive Policy",
        version_label="v1",
        source_path=source_key,
        content_sha256=digest_override or hashlib.sha256(content).hexdigest(),
        chunks=stored_chunks,
    )
    vectors = FakeVectorStore()
    service = PolicyReindexService(
        repository=FakeRepository(document),
        source_storage=storage,
        embedding_provider=FakeEmbeddings(),
        vector_store=vectors,
    )
    return service, vectors, document, content


def test_reindex_rebuilds_vectors_with_mysql_ids_and_verified_source(tmp_path):
    service, vectors, document, content = _build_fixture(tmp_path)

    result = service.reindex(policy_document_id=document.policy_document_id)

    assert result.policy_document_id == 7
    assert result.indexed_count == len(document.chunks)
    assert result.content_sha256 == hashlib.sha256(content).hexdigest()
    assert tuple(record.vector_record_id for record in vectors.records) == tuple(
        chunk.vector_record_id for chunk in document.chunks
    )
    assert "page_start" not in vectors.records[0].metadata
    assert vectors.records[0].metadata["section_title"] == "Test Drive Policy"


def test_reindex_rejects_source_hash_mismatch(tmp_path):
    service, _, document, _ = _build_fixture(tmp_path, digest_override="0" * 64)

    with pytest.raises(PolicySourceIntegrityError):
        service.reindex(policy_document_id=document.policy_document_id)


def test_reindex_rejects_missing_retained_source(tmp_path):
    service, _, document, _ = _build_fixture(tmp_path)
    (tmp_path / "sources" / document.source_path).unlink()

    with pytest.raises(PolicySourceUnavailableError):
        service.reindex(policy_document_id=document.policy_document_id)


def test_reindex_rejects_unknown_policy(tmp_path):
    service, _, _, _ = _build_fixture(tmp_path)

    with pytest.raises(PolicyDocumentNotFoundError):
        service.reindex(policy_document_id=999)


def test_reindex_rejects_invalid_policy_id(tmp_path):
    service, _, _, _ = _build_fixture(tmp_path)

    with pytest.raises(ValueError):
        service.reindex(policy_document_id=True)
