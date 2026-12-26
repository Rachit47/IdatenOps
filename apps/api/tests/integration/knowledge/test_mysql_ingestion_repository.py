"""MySQL integration checks for policy ingestion.

Set IDATENOPS_TEST_DATABASE_URL to an isolated MySQL 8 test database loaded
with the approved IdatenOps schema. No local substitute database is used.
"""
from contextlib import contextmanager
import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from idatenops.knowledge.ingestion.service import NewPolicyChunk
from idatenops.knowledge.mysql_ingestion_repository import (
    MySQLPolicyIngestionRepository,
    PolicyVersionConflictError,
)


@pytest.fixture()
def repository():
    database_url = os.getenv("IDATENOPS_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set IDATENOPS_TEST_DATABASE_URL for MySQL integration tests")
    url = make_url(database_url)
    if url.drivername != "mysql+pymysql" or not url.database or not url.database.lower().endswith("_test"):
        pytest.fail("IDATENOPS_TEST_DATABASE_URL must target an isolated MySQL test database")

    engine = create_engine(database_url, pool_pre_ping=True)
    document_code = f"IT-{uuid4().hex[:24].upper()}"
    with engine.connect() as connection:
        connection.execute(text("SELECT policy_document_id FROM policy_documents LIMIT 0"))
        connection.execute(text("SELECT policy_chunk_id FROM policy_chunks LIMIT 0"))

    @contextmanager
    def session_scope():
        with Session(engine) as session:
            yield session

    instance = MySQLPolicyIngestionRepository(session_scope)
    instance.test_document_code = document_code
    yield instance

    with engine.begin() as connection:
        connection.execute(
            text("DELETE pc FROM policy_chunks pc JOIN policy_documents pd "
                 "ON pd.policy_document_id = pc.policy_document_id "
                 "WHERE pd.document_code = :code"),
            {"code": document_code},
        )
        connection.execute(
            text("DELETE FROM policy_documents WHERE document_code = :code"),
            {"code": document_code},
        )
    engine.dispose()


def sample_chunks():
    return (
        NewPolicyChunk(0, "Approved sales policy text.", "Test drives", 2, 3),
        NewPolicyChunk(1, "Second policy paragraph.", "Test drives", 3, 3),
    )


def test_save_persists_document_and_chunks_without_page_columns(repository):
    result = repository.save_document_and_chunks(
        document_code=repository.test_document_code, title="Test Drive Policy", version_label="v1",
        source_name="test-drive-policy.pdf", content_sha256="a" * 64,
        chunks=sample_chunks(),
    )
    assert result.duplicate is False
    assert result.policy_document_id > 0
    assert len(result.policy_chunk_ids) == 2
    assert len(set(result.vector_record_ids)) == 2
    assert all(value.startswith("policy-") for value in result.vector_record_ids)


def test_same_version_and_same_hash_is_idempotent(repository):
    first = repository.save_document_and_chunks(
        document_code=repository.test_document_code, title="Test Drive Policy", version_label="v1",
        source_name="test-drive-policy.pdf", content_sha256="b" * 64,
        chunks=sample_chunks(),
    )
    second = repository.save_document_and_chunks(
        document_code=repository.test_document_code, title="Renamed source title", version_label="v1",
        source_name="renamed.pdf", content_sha256="b" * 64,
        chunks=sample_chunks(),
    )
    assert second.duplicate is True
    assert second.policy_document_id == first.policy_document_id
    assert second.policy_chunk_ids == first.policy_chunk_ids
    assert second.vector_record_ids == first.vector_record_ids


def test_same_version_with_different_hash_is_rejected(repository):
    repository.save_document_and_chunks(
        document_code=repository.test_document_code, title="Test Drive Policy", version_label="v1",
        source_name="test-drive-policy.pdf", content_sha256="c" * 64,
        chunks=sample_chunks(),
    )
    with pytest.raises(PolicyVersionConflictError):
        repository.save_document_and_chunks(
            document_code=repository.test_document_code, title="Test Drive Policy", version_label="v1",
            source_name="changed.pdf", content_sha256="d" * 64,
            chunks=sample_chunks(),
        )


def test_new_version_creates_new_document(repository):
    first = repository.save_document_and_chunks(
        document_code=repository.test_document_code, title="Test Drive Policy", version_label="v1",
        source_name="v1.pdf", content_sha256="e" * 64, chunks=sample_chunks(),
    )
    second = repository.save_document_and_chunks(
        document_code=repository.test_document_code, title="Test Drive Policy", version_label="v2",
        source_name="v2.pdf", content_sha256="f" * 64, chunks=sample_chunks(),
    )
    assert second.policy_document_id != first.policy_document_id
    assert second.duplicate is False


def test_repository_loads_authoritative_document_and_chunks_for_reindex(repository):
    stored = repository.save_document_and_chunks(
        document_code=repository.test_document_code, title="Test Drive Policy", version_label="v1",
        source_name="policy-source-key.md", content_sha256="3" * 64,
        chunks=sample_chunks(),
    )
    document = repository.get_document_for_reindex(
        policy_document_id=stored.policy_document_id
    )
    assert document.document_code == repository.test_document_code
    assert document.source_path == "policy-source-key.md"
    assert document.content_sha256 == "3" * 64
    assert tuple(chunk.policy_chunk_id for chunk in document.chunks) == stored.policy_chunk_ids
    assert tuple(chunk.vector_record_id for chunk in document.chunks) == stored.vector_record_ids
    assert document.chunks[0].chunk_text == "Approved sales policy text."


def test_repository_rejects_unknown_document_for_reindex(repository):
    from idatenops.knowledge.reindexing import PolicyDocumentNotFoundError

    with pytest.raises(PolicyDocumentNotFoundError):
        repository.get_document_for_reindex(policy_document_id=9_999_999_999)


def test_invalid_page_provenance_is_rejected_before_database_write(repository):
    invalid = (NewPolicyChunk(0, "Text", "Section", 4, 2),)
    with pytest.raises(ValueError, match="page_end cannot be before"):
        repository.save_document_and_chunks(
            document_code=repository.test_document_code, title="Test Drive Policy", version_label="v1",
            source_name="policy.pdf", content_sha256="1" * 64, chunks=invalid,
        )


def test_repository_exposes_authoritative_ids_for_reconciliation(repository):
    stored = repository.save_document_and_chunks(
        document_code=repository.test_document_code, title="Test Drive Policy", version_label="v1",
        source_name="test-drive-policy.pdf", content_sha256="2" * 64,
        chunks=sample_chunks(),
    )
    assert repository.get_vector_record_ids(policy_document_id=stored.policy_document_id) == stored.vector_record_ids
