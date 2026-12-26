from idatenops.knowledge.indexing import IndexablePolicyChunk, index_policy_chunks


class FakeEmbeddings:
    dimensions = 2

    def embed_documents(self, texts):
        return [[0.1, 0.2] for _ in texts]


class FakeVectorStore:
    def __init__(self):
        self.records = []

    def upsert(self, records):
        self.records.extend(records)


def test_page_provenance_is_added_to_chroma_metadata():
    store = FakeVectorStore()
    chunk = IndexablePolicyChunk(
        policy_chunk_id=11,
        policy_document_id=5,
        vector_record_id="policy-abc",
        chunk_text="Test drive rules.",
        document_code="TD-POLICY",
        version_label="v1",
        section_title="Eligibility",
        page_start=4,
        page_end=5,
    )
    result = index_policy_chunks([chunk], embedding_provider=FakeEmbeddings(), vector_store=store)
    assert result.indexed_count == 1
    assert store.records[0].metadata["page_start"] == 4
    assert store.records[0].metadata["page_end"] == 5
    assert "page_start" not in store.records[0].document


def test_missing_page_provenance_is_not_fabricated():
    store = FakeVectorStore()
    chunk = IndexablePolicyChunk(
        policy_chunk_id=12,
        policy_document_id=5,
        vector_record_id="policy-def",
        chunk_text="Test drive rules.",
        document_code="TD-POLICY",
        version_label="v1",
    )
    index_policy_chunks([chunk], embedding_provider=FakeEmbeddings(), vector_store=store)
    assert "page_start" not in store.records[0].metadata
    assert "page_end" not in store.records[0].metadata
