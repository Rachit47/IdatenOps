from __future__ import annotations

from contextlib import contextmanager
from datetime import date
import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from idatenops.infrastructure.settings import AppSettings
from idatenops.knowledge.runtime import build_policy_knowledge_runtime
from idatenops.knowledge.vector_store import VectorSearchHit


class FakeEmbeddings:
    dimensions = 3

    def embed_documents(self, texts):
        return [[0.1, 0.2, 0.3] for _ in texts]

    def embed_query(self, text):
        return [0.1, 0.2, 0.3]


class FakeVectorStore:
    def __init__(self):
        self.records = {}

    def upsert(self, records):
        for record in records:
            self.records[record.vector_record_id] = record

    def search(self, query_embedding, *, limit):
        return [
            VectorSearchHit(
                vector_record_id=record.vector_record_id,
                document="Untrusted copied vector text",
                metadata={"status": "approved"},
                cosine_distance=0.1,
            )
            for record in list(self.records.values())[:limit]
        ]


def _database_scope(engine):
    @contextmanager
    def scope():
        with Session(engine) as session:
            yield session
    return scope


def test_policy_upload_persistence_reindex_and_mysql_verified_retrieval(tmp_path, request):
    database_url = os.getenv("IDATENOPS_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set IDATENOPS_TEST_DATABASE_URL for MySQL integration tests")
    url = make_url(database_url)
    if url.drivername != "mysql+pymysql" or not url.database or not url.database.lower().endswith("_test"):
        pytest.fail("IDATENOPS_TEST_DATABASE_URL must target an isolated MySQL test database")
    engine = create_engine(database_url, pool_pre_ping=True)
    document_code = f"PIPELINE-{uuid4().hex[:20].upper()}"
    with engine.connect() as connection:
        connection.execute(text("SELECT policy_document_id FROM policy_documents LIMIT 0"))
        connection.execute(text("SELECT policy_chunk_id FROM policy_chunks LIMIT 0"))

    def cleanup():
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

    request.addfinalizer(cleanup)

    vectors = FakeVectorStore()
    settings = AppSettings(
        app_env="test",
        enable_dev_endpoints=False,
        enable_mcp=False,
        policy_chunk_size=80,
        policy_chunk_overlap=10,
        policy_source_root=str(tmp_path / "policy_sources"),
        chroma_persist_dir=str(tmp_path / "chroma"),
    )
    runtime = build_policy_knowledge_runtime(
        settings=settings,
        embedding_provider=FakeEmbeddings(),
        vector_store=vectors,
        session_scope_factory=_database_scope(engine),
    )

    source = (
        "# Test Drive Eligibility\n\n"
        "A salesperson must confirm that the vehicle is available and has "
        "passed its inspection before a test drive."
    ).encode("utf-8")
    result = runtime.ingest_policy_source(
        filename="test-drive-policy.md",
        content=source,
        document_code=document_code,
        title="Test Drive SOP",
        version_label="v1",
    )

    assert result.duplicate is False
    assert result.chunk_count == result.indexed_count == 1
    original_ids = tuple(vectors.records)

    with engine.connect() as connection:
        status_before_approval = connection.execute(
            text("SELECT status FROM policy_documents WHERE policy_document_id = :id"),
            {"id": result.policy_document_id},
        ).scalar_one()
    assert status_before_approval == "draft"
    draft_retrieval = runtime.retriever.retrieve(
        "What must be checked before a test drive?",
        as_of=date.today(),
    )
    assert draft_retrieval.evidence == ()
    assert draft_retrieval.no_evidence_reason == "no_current_approved_evidence"

    # Simulate a separately authorized policy approval. Upload itself did not approve it.
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE policy_documents SET status = 'approved' WHERE policy_document_id = :id"),
            {"id": result.policy_document_id},
        )

    # Simulate loss of the vector index, then rebuild it from MySQL chunk rows.
    vectors.records.clear()
    reindex_result = runtime.reindex_policy_document(
        policy_document_id=result.policy_document_id
    )
    assert reindex_result.indexed_count == result.chunk_count
    assert tuple(vectors.records) == original_ids

    retrieved = runtime.retriever.retrieve(
        "What must be checked before a test drive?",
        as_of=date.today(),
    )
    assert len(retrieved.evidence) == 1
    assert "passed its inspection" in retrieved.evidence[0].chunk_text
    assert retrieved.evidence[0].chunk_text != "Untrusted copied vector text"

