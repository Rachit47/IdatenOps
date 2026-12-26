"""Unit and security tests for multi-tenant ChromaDB schema, policy audience isolation, and migration 003."""

from __future__ import annotations

import hashlib
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.dialects import mysql

from idatenops.knowledge.indexing import IndexablePolicyChunk, index_policy_chunks
from idatenops.knowledge.ingestion.models import (
    PolicyChunkForReindex,
    PolicyDocumentForReindex,
)
from idatenops.knowledge.ingestion.source_storage import PolicySourceStorage
from idatenops.knowledge.mysql_ingestion_repository import _stable_vector_id
from idatenops.knowledge.mysql_policy_repository import (
    MySQLPolicyEvidenceRepository,
    _POLICY_EVIDENCE_TENANT_AUDIENCE_QUERY,
    _POLICY_EVIDENCE_TENANT_QUERY,
)
from idatenops.knowledge.reindexing import PolicyReindexService
from idatenops.knowledge.retrieval import PolicyEvidenceRecord, PolicyRetriever
from idatenops.knowledge.vector_store import (
    ChromaVectorStore,
    VECTOR_METADATA_SCHEMA_VERSION,
    VectorSearchHit,
    build_policy_where_filter,
    policy_collection_name,
)

REPO_ROOT = Path(__file__).resolve().parents[5]


class _FakeEmbeddings:
    dimensions = 3

    def embed_documents(self, texts):
        return [[0.1, 0.2, 0.3] for _ in texts]

    def embed_query(self, text):
        return [0.1, 0.2, 0.3]


class _FakeCollection:
    metadata = {"hnsw:space": "cosine"}

    def __init__(self):
        self.query_call = None

    def upsert(self, **kwargs):
        pass

    def query(self, **kwargs):
        self.query_call = kwargs
        return {
            "ids": [["v1"]],
            "documents": [["doc"]],
            "metadatas": [[{"tenant_id": 1, "audience": "customer_public"}]],
            "distances": [[0.1]],
        }

    def delete(self, **kwargs):
        pass

    def get(self, **kwargs):
        return {"ids": []}


class _CapturingVectorStore:
    def __init__(self, hits=()):
        self.records = []
        self.hits = list(hits)
        self.last_where = None

    def upsert(self, records):
        self.records.extend(records)

    def search(self, embedding, *, limit, where=None):
        self.last_where = where
        return self.hits[:limit]


class _FakeEvidenceRepo:
    def __init__(self, rows):
        self.rows = rows
        self.last_tenant_id = None
        self.last_audiences = None

    def get_by_vector_ids(self, ids, *, as_of, tenant_id=None, allowed_audiences=None):
        self.last_tenant_id = tenant_id
        self.last_audiences = allowed_audiences
        return self.rows


def test_build_policy_where_filter_and_collection_name():
    assert build_policy_where_filter() is None
    assert build_policy_where_filter(tenant_id=5) == {"tenant_id": 5}
    assert build_policy_where_filter(allowed_audiences=["customer_public"]) == {
        "audience": "customer_public"
    }
    assert build_policy_where_filter(
        tenant_id=5, allowed_audiences=["customer_public", "both"]
    ) == {
        "$and": [
            {"tenant_id": 5},
            {"audience": {"$in": ["both", "customer_public"]}},
        ]
    }
    with pytest.raises(ValueError):
        build_policy_where_filter(tenant_id=0)
    with pytest.raises(ValueError):
        build_policy_where_filter(allowed_audiences=["secret_internal"])

    assert policy_collection_name("policy_chunks") == "policy_chunks"
    assert policy_collection_name("policy_chunks", tenant_id=7) == "policy_chunks_t7"
    with pytest.raises(ValueError):
        policy_collection_name("policy_chunks", tenant_id=True)


def test_chroma_search_forwards_where_only_when_provided():
    coll = _FakeCollection()
    store = ChromaVectorStore(coll, embedding_dimensions=3)

    store.search([0.1, 0.2, 0.3], limit=3)
    assert "where" not in coll.query_call

    where = {"tenant_id": 1}
    store.search([0.1, 0.2, 0.3], limit=3, where=where)
    assert coll.query_call["where"] == where

    with pytest.raises(ValueError):
        store.search([0.1, 0.2, 0.3], limit=3, where={})


def test_indexing_writes_v2_tenant_audience_and_model_metadata():
    store = _CapturingVectorStore()
    chunk = IndexablePolicyChunk(
        policy_chunk_id=101,
        policy_document_id=11,
        vector_record_id="v-t1-101",
        chunk_text="Showroom hours are 10am to 7pm.",
        document_code="FAQ-HOURS",
        version_label="v1",
        page_start=1,
        page_end=2,
        tenant_id=9,
        audience="customer_public",
        embedding_model="all-MiniLM-L6-v2",
    )
    index_policy_chunks([chunk], embedding_provider=_FakeEmbeddings(), vector_store=store)
    meta = store.records[0].metadata
    assert meta["metadata_schema_version"] == VECTOR_METADATA_SCHEMA_VERSION
    assert meta["tenant_id"] == 9
    assert meta["audience"] == "customer_public"
    assert meta["embedding_model"] == "all-MiniLM-L6-v2"
    assert meta["page_start"] == 1
    assert meta["page_end"] == 2

    with pytest.raises(ValueError, match="audience"):
        index_policy_chunks(
            [
                IndexablePolicyChunk(
                    policy_chunk_id=1,
                    policy_document_id=1,
                    vector_record_id="bad",
                    chunk_text="x",
                    document_code="C",
                    version_label="v1",
                    audience="unrestricted",
                )
            ],
            embedding_provider=_FakeEmbeddings(),
            vector_store=store,
        )


def test_retriever_blocks_cross_tenant_and_internal_policies_even_if_chroma_tampered():
    # Simulate tampered Chroma returning hits from tenant 2 and an internal SOP.
    tampered_hits = [
        VectorSearchHit("v-public-t1", "fake", {"tenant_id": 1, "audience": "customer_public"}, 0.1),
        VectorSearchHit("v-internal-t1", "fake", {"tenant_id": 1, "audience": "customer_public"}, 0.05),
        VectorSearchHit("v-public-t2", "fake", {"tenant_id": 1, "audience": "customer_public"}, 0.01),
    ]
    mysql_rows = [
        PolicyEvidenceRecord(
            policy_chunk_id=1, policy_document_id=1, vector_record_id="v-public-t1",
            chunk_text="Approved public FAQ.", document_code="FAQ-1", title="FAQ",
            version_label="v1", status="approved", effective_from=None, effective_to=None,
            tenant_id=1, audience="customer_public",
        ),
        PolicyEvidenceRecord(
            policy_chunk_id=2, policy_document_id=2, vector_record_id="v-internal-t1",
            chunk_text="SECRET INTERNAL DISCOUNT MARGIN.", document_code="SOP-INT", title="Internal",
            version_label="v1", status="approved", effective_from=None, effective_to=None,
            tenant_id=1, audience="internal",
        ),
        PolicyEvidenceRecord(
            policy_chunk_id=3, policy_document_id=3, vector_record_id="v-public-t2",
            chunk_text="Tenant 2 FAQ.", document_code="FAQ-2", title="T2 FAQ",
            version_label="v1", status="approved", effective_from=None, effective_to=None,
            tenant_id=2, audience="customer_public",
        ),
    ]
    vectors = _CapturingVectorStore(tampered_hits)
    repo = _FakeEvidenceRepo(mysql_rows)
    retriever = PolicyRetriever(
        embedding_provider=_FakeEmbeddings(),
        vector_store=vectors,
        repository=repo,
        approved_status="approved",
    )

    result = retriever.retrieve(
        "discount policy",
        as_of=date(2026, 12, 1),
        tenant_id=1,
        allowed_audiences=frozenset({"customer_public", "both"}),
    )

    assert vectors.last_where == {
        "$and": [
            {"tenant_id": 1},
            {"audience": {"$in": ["both", "customer_public"]}},
        ]
    }
    assert repo.last_tenant_id == 1
    assert repo.last_audiences == frozenset({"customer_public", "both"})
    assert [e.citation.policy_chunk_id for e in result.evidence] == [1]
    assert result.evidence[0].citation.audience == "customer_public"


def test_mysql_policy_queries_compile_and_scope_tenant_and_audience():
    dialect = mysql.dialect()
    for stmt in (_POLICY_EVIDENCE_TENANT_QUERY, _POLICY_EVIDENCE_TENANT_AUDIENCE_QUERY):
        sql = str(stmt.compile(dialect=dialect))
        assert "pd.tenant_id" in sql
        assert "pd.audience" in sql

    calls = []

    class _Session:
        def execute(self, stmt, params):
            calls.append(params)

            class _R:
                def mappings(self):
                    return self

                def all(self):
                    return []

            return _R()

    @contextmanager
    def scope():
        yield _Session()

    repo = MySQLPolicyEvidenceRepository(scope)
    repo.get_by_vector_ids(
        ["v1"],
        as_of=date(2026, 12, 1),
        tenant_id=4,
        allowed_audiences=["customer_public", "both"],
    )
    assert calls[0]["tenant_id"] == 4
    assert calls[0]["allowed_audiences"] == ["both", "customer_public"]


def test_stable_vector_id_is_distinct_across_tenants():
    digest = "a" * 64
    id_t1 = _stable_vector_id("SOP-1", "v1", digest, 0, tenant_id=1)
    id_t2 = _stable_vector_id("SOP-1", "v1", digest, 0, tenant_id=2)
    assert id_t1 != id_t2


def test_reindex_preserves_tenant_audience_and_page_provenance(tmp_path):
    content = b"# FAQ\n\nWe offer inspected used cars."
    storage = PolicySourceStorage(tmp_path / "sources")
    source_key = storage.store(filename="faq.md", content=content)
    doc = PolicyDocumentForReindex(
        policy_document_id=5,
        document_code="FAQ-1",
        title="Public FAQ",
        version_label="v1",
        source_path=source_key,
        content_sha256=hashlib.sha256(content).hexdigest(),
        tenant_id=3,
        audience="customer_public",
        chunks=(
            PolicyChunkForReindex(
                policy_chunk_id=9,
                chunk_index=0,
                chunk_text="We offer inspected used cars.",
                section_title="FAQ",
                vector_record_id="v-faq-9",
                page_start=2,
                page_end=3,
            ),
        ),
    )

    class _Repo:
        def get_document_for_reindex(self, *, policy_document_id):
            return doc

    vectors = _CapturingVectorStore()
    PolicyReindexService(
        repository=_Repo(),
        source_storage=storage,
        embedding_provider=_FakeEmbeddings(),
        vector_store=vectors,
    ).reindex(policy_document_id=5, embedding_model="all-MiniLM-L6-v2")

    meta = vectors.records[0].metadata
    assert meta["tenant_id"] == 3
    assert meta["audience"] == "customer_public"
    assert meta["page_start"] == 2
    assert meta["page_end"] == 3
    assert meta["embedding_model"] == "all-MiniLM-L6-v2"


def test_migration_003_and_complete_schema_are_present_and_non_destructive():
    fwd = REPO_ROOT / "db" / "migrations" / "003_vector_audience_provenance_and_constraints.sql"
    rb = REPO_ROOT / "db" / "migrations" / "003_vector_audience_provenance_and_constraints_rollback.sql"
    complete = REPO_ROOT / "db" / "schema" / "IdatenOps_schema_complete.sql"

    for p in (fwd, rb, complete):
        assert p.exists(), f"Missing {p}"
        assert p.stat().st_size > 200

    for safe_file in (fwd, complete):
        exec_sql = "\n".join(
            line for line in safe_file.read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("--")
        ).upper()
        assert "DROP TABLE" not in exec_sql
        assert "TRUNCATE" not in exec_sql
        assert "DELETE FROM" not in exec_sql

    complete_text = complete.read_text(encoding="utf-8")
    for token in (
        "CREATE TABLE vector_index_registry",
        "audience VARCHAR(24) NOT NULL DEFAULT 'internal'",
        "page_start INT UNSIGNED NULL",
        "is_published BOOLEAN NOT NULL DEFAULT FALSE",
        "rescheduled_from_booking_id BIGINT UNSIGNED NULL",
        "chk_audit_actor_type",
        "fk_agent_run_initiator",
        "fk_proposal_decided_by_user",
        "fk_pij_policy_doc",
        "fk_cm_lead",
        "fk_cdoc_verifier",
        "fk_ln_author_user",
        "uq_tenant_stock_number",
        "uq_tenant_lead_code",
        "uq_tenant_policy_version",
        "uq_mem_scope_owner_key",
        "uq_perm_set_scope_code",
    ):
        assert token in complete_text, f"Expected '{token}' in IdatenOps_schema_complete.sql"
