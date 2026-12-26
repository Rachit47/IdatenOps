from idatenops.knowledge.runtime import build_policy_knowledge_runtime

class FakeEmbeddings:
    dimensions = 3
    def embed_documents(self, texts): return [[0.1, 0.2, 0.3] for _ in texts]
    def embed_query(self, text): return [0.1, 0.2, 0.3]

class FakeVectorStore:
    pass

def test_runtime_factory_reuses_shared_embedding_and_vector_adapters(tmp_path, monkeypatch):
    monkeypatch.setenv("IDATENOPS_POLICY_APPROVED_STATUS", "approved")
    embeddings = FakeEmbeddings()
    vectors = FakeVectorStore()
    runtime = build_policy_knowledge_runtime(
        embedding_provider=embeddings,
        vector_store=vectors,
        source_root=tmp_path,
    )
    assert runtime.embedding_provider is embeddings
    assert runtime.vector_store is vectors
    assert runtime.source_storage is not None
    assert runtime.ingestion_service is not None
    assert runtime.retriever is not None
    assert runtime.reindex_service is not None
