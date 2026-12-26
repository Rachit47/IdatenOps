from datetime import date
from types import SimpleNamespace

import pytest

from idatenops.knowledge.retrieval import PolicyEvidenceRecord, PolicyRetriever
from idatenops.knowledge.vector_store import VectorSearchHit


class FakeEmbeddings:
    def embed_query(self, text):
        assert text == "test-drive cancellation rule"
        return [0.1, 0.2, 0.3]


class FakeVectors:
    def __init__(self, hits):
        self.hits = hits
        self.limit = None

    def search(self, embedding, *, limit):
        self.limit = limit
        return self.hits[:limit]


class FakeRepository:
    def __init__(self, rows):
        self.rows = rows
        self.ids = None
        self.as_of = None

    def get_by_vector_ids(self, ids, *, as_of):
        self.ids = list(ids)
        self.as_of = as_of
        return self.rows


def row(chunk_id=1, vector_id="v1", status="approved", start=None, end=None):
    return PolicyEvidenceRecord(
        policy_chunk_id=chunk_id,
        policy_document_id=10,
        vector_record_id=vector_id,
        chunk_text=f"Verified source text {chunk_id}",
        document_code="SOP-TEST",
        title="Test procedure",
        version_label="v2",
        status=status,
        effective_from=start,
        effective_to=end,
        section_title="Bookings",
    )


def hit(vector_id, distance=0.2):
    return VectorSearchHit(vector_id, "UNTRUSTED CHROMA COPY", {"status": "approved"}, distance)


def build(rows, hits):
    vectors = FakeVectors(hits)
    repository = FakeRepository(rows)
    service = PolicyRetriever(
        embedding_provider=FakeEmbeddings(),
        vector_store=vectors,
        repository=repository,
        approved_status="approved",
    )
    return service, vectors, repository


def test_returns_only_mysql_verified_current_approved_evidence():
    service, vectors, repository = build(
        [row(1, "v1"), row(2, "v2", status="draft"), row(3, "v3", end=date(2026, 1, 1))],
        [hit("v1"), hit("v2", 0.1), hit("v3", 0.15), hit("missing", 0.05)],
    )
    result = service.retrieve("test-drive cancellation rule", as_of=date(2026, 6, 1), top_k=2)
    assert [item.citation.policy_chunk_id for item in result.evidence] == [1]
    assert result.evidence[0].chunk_text == "Verified source text 1"
    assert result.evidence[0].chunk_text != "UNTRUSTED CHROMA COPY"
    assert result.candidate_count == 4
    assert result.verified_count == 1
    assert result.no_evidence_reason is None
    assert vectors.limit == 8
    assert repository.ids == ["v1", "v2", "v3", "missing"]


def test_effective_from_is_inclusive_and_future_policy_is_rejected():
    service, _, _ = build(
        [row(1, "v1", start=date(2026, 6, 1))], [hit("v1")]
    )
    result = service.retrieve("test-drive cancellation rule", as_of=date(2026, 6, 1))
    assert len(result.evidence) == 1

    future_service, _, _ = build(
        [row(1, "v1", start=date(2026, 6, 2))], [hit("v1")]
    )
    future_result = future_service.retrieve(
        "test-drive cancellation rule", as_of=date(2026, 6, 1)
    )
    assert future_result.no_evidence_reason == "no_current_approved_evidence"


def test_effective_to_is_inclusive():
    service, _, _ = build([row(1, "v1", end=date(2026, 6, 1))], [hit("v1")])
    result = service.retrieve("test-drive cancellation rule", as_of=date(2026, 6, 1))
    assert len(result.evidence) == 1


def test_deduplicates_same_chunk_and_uses_mysql_source_text():
    service, _, _ = build([row(1, "v1")], [hit("v1", 0.2), hit("v1", 0.3)])
    result = service.retrieve("test-drive cancellation rule", as_of=date(2026, 6, 1))
    assert len(result.evidence) == 1


def test_no_vector_candidates_returns_clear_empty_result():
    service, _, _ = build([], [])
    result = service.retrieve("test-drive cancellation rule", as_of=date(2026, 6, 1))
    assert result.evidence == ()
    assert result.no_evidence_reason == "no_vector_candidates"


def test_rejects_bad_inputs():
    service, _, _ = build([], [])
    with pytest.raises(ValueError):
        service.retrieve(" ", as_of=date(2026, 6, 1))
    with pytest.raises(ValueError):
        service.retrieve("test-drive cancellation rule", as_of=date(2026, 6, 1), top_k=0)


def test_rejects_reranker_duplicates():
    class DuplicateReranker:
        def rerank(self, query, candidates):
            return [candidates[0], candidates[0]]

    service = PolicyRetriever(
        embedding_provider=FakeEmbeddings(),
        vector_store=FakeVectors([hit("v1")]),
        repository=FakeRepository([row(1, "v1")]),
        reranker=DuplicateReranker(),
        approved_status="approved",
    )
    with pytest.raises(RuntimeError, match="duplicate"):
        service.retrieve("test-drive cancellation rule", as_of=date(2026, 6, 1))
