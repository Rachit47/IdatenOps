import pytest
from idatenops.knowledge.indexing import IndexablePolicyChunk, index_policy_chunks
from idatenops.knowledge.ingestion.models import StoredIngestion
from idatenops.knowledge.ingestion.service import NewPolicyChunk, PolicyIngestionService

# --- From test_indexing.py ---

class FakeEmbeddingProvider:
    dimensions = 3

    def embed_documents(self, texts):
        return [[0.1, 0.2, 0.3] for _ in texts]

    def embed_query(self, text):
        return [0.1, 0.2, 0.3]


class FakeVectorStore:
    def __init__(self):
        self.records = None

    def upsert(self, records):
        self.records = list(records)


def chunk(chunk_id=1, vector_id="policy-1-1"):
    return IndexablePolicyChunk(
        policy_chunk_id=chunk_id,
        policy_document_id=1,
        vector_record_id=vector_id,
        chunk_text="Manager approval is required.",
        document_code="SOP-TEST-DRIVE",
        version_label="1.0",
        section_title="Booking approval",
    )


def test_index_policy_chunks_embeds_and_upserts_metadata():
    store = FakeVectorStore()
    result = index_policy_chunks(
        [chunk()], embedding_provider=FakeEmbeddingProvider(), vector_store=store
    )
    assert result.indexed_count == 1
    assert result.vector_record_ids == ("policy-1-1",)
    assert store.records[0].metadata["policy_chunk_id"] == 1
    assert store.records[0].metadata["document_code"] == "SOP-TEST-DRIVE"


def test_index_empty_batch_is_noop():
    store = FakeVectorStore()
    result = index_policy_chunks(
        [], embedding_provider=FakeEmbeddingProvider(), vector_store=store
    )
    assert result.indexed_count == 0
    assert store.records is None


def test_index_rejects_duplicate_vector_ids():
    store = FakeVectorStore()
    with pytest.raises(ValueError):
        index_policy_chunks(
            [chunk(), chunk(chunk_id=2)],
            embedding_provider=FakeEmbeddingProvider(),
            vector_store=store,
        )
    assert store.records is None


def test_index_rejects_wrong_embedding_count():
    class BadProvider(FakeEmbeddingProvider):
        def embed_documents(self, texts):
            return []

    with pytest.raises(RuntimeError):
        index_policy_chunks(
            [chunk()], embedding_provider=BadProvider(), vector_store=FakeVectorStore()
        )



def test_indexing_rejects_wrong_embedding_dimensions_before_upsert():
    class WrongDimensionEmbeddings:
        dimensions = 3

        def embed_documents(self, texts):
            return [[0.1, 0.2] for _ in texts]

    store = FakeVectorStore()
    chunk = IndexablePolicyChunk(
        policy_chunk_id=20,
        policy_document_id=6,
        vector_record_id="policy-wrong-dimensions",
        chunk_text="A policy chunk.",
        document_code="SOP-1",
        version_label="v1",
    )

    import pytest
    with pytest.raises(ValueError, match="dimension"):
        index_policy_chunks(
            [chunk],
            embedding_provider=WrongDimensionEmbeddings(),
            vector_store=store,
        )

    assert store.records is None


# --- From test_ingestion_retry.py ---

class DuplicateRepository:
    def __init__(self):
        self.failure_codes = []

    def save_document_and_chunks(self, **kwargs):
        return StoredIngestion(9, (31,), ("policy-stable-id",), duplicate=True)

    def mark_indexing_failed(self, *, policy_document_id, reason_code):
        self.failure_codes.append(reason_code)


class Parser:
    def parse(self, filename, content):
        from idatenops.knowledge.ingestion.models import ParsedDocument, ParsedPage, SourceFormat
        return ParsedDocument(filename, SourceFormat.TEXT, (ParsedPage(1, "Retry this policy text."),))


class Chunker:
    def split(self, parsed):
        return (type("Chunk", (), {
            "chunk_index": 0,
            "chunk_text": "Retry this policy text.",
            "section_title": None,
            "page_start": 1,
            "page_end": 1,
        })(),)


class Embeddings:
    dimensions = 2

    def embed_documents(self, texts):
        return [[0.1, 0.2] for _ in texts]


class VectorStore:
    def __init__(self):
        self.upserts = 0

    def upsert(self, records):
        self.upserts += 1


def test_duplicate_ingestion_retries_vector_indexing():
    repository = DuplicateRepository()
    vectors = VectorStore()
    service = PolicyIngestionService(
        repository=repository,
        parser=Parser(),
        chunker=Chunker(),
        embedding_provider=Embeddings(),
        vector_store=vectors,
    )
    result = service.ingest(
        filename="policy.txt", content=b"Retry this policy text.",
        document_code="TD-POLICY", title="Test Drive Policy", version_label="v1",
    )
    assert result.duplicate is True
    assert result.indexed_count == 1
    assert vectors.upserts == 1
