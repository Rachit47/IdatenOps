import pytest

from idatenops.knowledge.vector_store import ChromaVectorStore, VectorRecord


class FakeCollection:
    metadata = {"hnsw:space": "cosine"}

    def __init__(self):
        self.upsert_call = None
        self.query_call = None
        self.deleted = None
        self.get_call = None

    def upsert(self, **kwargs):
        self.upsert_call = kwargs

    def query(self, **kwargs):
        self.query_call = kwargs
        return {
            "ids": [["chunk-1"]],
            "documents": [["Approved test drive rule"]],
            "metadatas": [[{"policy_chunk_id": 1}]],
            "distances": [[0.12]],
        }

    def delete(self, **kwargs):
        self.deleted = kwargs

    def get(self, **kwargs):
        self.get_call = kwargs
        return {"ids": ["chunk-1"]}


def make_record(record_id="chunk-1"):
    return VectorRecord(
        vector_record_id=record_id,
        document="Approved test drive rule",
        embedding=[0.1, 0.2, 0.3],
        metadata={"policy_chunk_id": 1, "document_code": "SOP-1"},
    )


def test_upsert_passes_explicit_vectors_and_metadata():
    collection = FakeCollection()
    store = ChromaVectorStore(collection, embedding_dimensions=3)
    store.upsert([make_record()])
    assert collection.upsert_call["ids"] == ["chunk-1"]
    assert collection.upsert_call["embeddings"] == [[0.1, 0.2, 0.3]]
    assert collection.upsert_call["documents"] == ["Approved test drive rule"]


def test_upsert_rejects_duplicate_ids_before_database_call():
    collection = FakeCollection()
    store = ChromaVectorStore(collection, embedding_dimensions=3)
    with pytest.raises(ValueError):
        store.upsert([make_record(), make_record()])
    assert collection.upsert_call is None


def test_upsert_rejects_dimension_mismatch():
    collection = FakeCollection()
    store = ChromaVectorStore(collection, embedding_dimensions=3)
    with pytest.raises(ValueError):
        store.upsert([VectorRecord("x", "text", [1.0], {"a": 1})])
    assert collection.upsert_call is None


def test_collection_rejects_wrong_distance_metric():
    collection = FakeCollection()
    collection.metadata = {"hnsw:space": "l2"}
    with pytest.raises(ValueError):
        ChromaVectorStore(collection, embedding_dimensions=3)


def test_search_returns_typed_hits_and_uses_cosine_vector_query():
    collection = FakeCollection()
    store = ChromaVectorStore(collection, embedding_dimensions=3)
    hits = store.search([0.2, 0.3, 0.4], limit=2)
    assert hits[0].vector_record_id == "chunk-1"
    assert hits[0].cosine_distance == 0.12
    assert collection.query_call["n_results"] == 2
    assert collection.query_call["include"] == ["documents", "metadatas", "distances"]


def test_search_rejects_invalid_limit_and_vector_shape():
    store = ChromaVectorStore(FakeCollection(), embedding_dimensions=3)
    with pytest.raises(ValueError):
        store.search([0.1, 0.2, 0.3], limit=0)
    with pytest.raises(ValueError):
        store.search([0.1], limit=2)


def test_delete_rejects_duplicate_ids():
    collection = FakeCollection()
    store = ChromaVectorStore(collection, embedding_dimensions=3)
    with pytest.raises(ValueError):
        store.delete(["x", "x"])
    assert collection.deleted is None


def test_existing_ids_checks_only_requested_chroma_ids():
    collection = FakeCollection()
    store = ChromaVectorStore(collection, embedding_dimensions=3)
    assert store.existing_ids(["chunk-1", "missing"]) == ("chunk-1",)
    assert collection.get_call == {"ids": ["chunk-1", "missing"], "include": []}
