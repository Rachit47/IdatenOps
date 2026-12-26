"""Composition root for the policy knowledge runtime.

The factory wires existing adapters. Imports and model/client construction are
lazy so importing the FastAPI application does not download a model or open
Chroma/MySQL connections.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, ContextManager

from sqlalchemy.orm import Session

from idatenops.infrastructure.settings import AppSettings, get_settings
from idatenops.knowledge.embeddings import (
    EmbeddingProvider,
    SentenceTransformerEmbeddingProvider,
)
from idatenops.knowledge.ingestion.chunking import RecursiveChunker
from idatenops.knowledge.ingestion.parser import DocumentParser
from idatenops.knowledge.ingestion.models import IngestionResult
from idatenops.knowledge.ingestion.service import PolicyIngestionService
from idatenops.knowledge.ingestion.source_storage import PolicySourceStorage
from idatenops.knowledge.mysql_ingestion_repository import (
    MySQLPolicyIngestionRepository,
)
from idatenops.knowledge.mysql_policy_repository import (
    MySQLPolicyEvidenceRepository,
)
from idatenops.knowledge.reindexing import PolicyReindexResult, PolicyReindexService
from idatenops.knowledge.retrieval import PolicyRetriever
from idatenops.knowledge.vector_store import ChromaVectorStore


@dataclass(frozen=True, slots=True)
class PolicyKnowledgeRuntime:
    """Shared adapters and use cases for policy ingestion and retrieval."""

    embedding_provider: EmbeddingProvider
    vector_store: ChromaVectorStore
    source_storage: PolicySourceStorage
    ingestion_service: PolicyIngestionService
    reindex_service: PolicyReindexService
    retriever: PolicyRetriever

    def ingest_policy_source(
        self,
        *,
        filename: str,
        content: bytes,
        document_code: str,
        title: str,
        version_label: str,
        tenant_id: int | None = None,
        audience: str = "internal",
    ) -> IngestionResult:
        """Validate first, retain the original, then persist and index it."""
        return self.ingestion_service.ingest(
            filename=filename,
            content=content,
            document_code=document_code,
            title=title,
            version_label=version_label,
            tenant_id=tenant_id,
            audience=audience,
            source_path_factory=lambda: self.source_storage.store(
                filename=filename,
                content=content,
            ),
        )

    def reindex_policy_document(
        self, *, policy_document_id: int
    ) -> PolicyReindexResult:
        """Rebuild all Chroma vectors from the verified retained source file."""
        return self.reindex_service.reindex(policy_document_id=policy_document_id)


def build_policy_knowledge_runtime(
    *,
    settings: AppSettings | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
    session_scope_factory: Callable[[], ContextManager[Session]] | None = None,
    source_root: str | Path | None = None,
) -> PolicyKnowledgeRuntime:
    """Build the shared ingestion, re-indexing and retrieval services.

    Optional adapters make the factory testable. Production callers normally
    use typed settings and the existing database session provider.
    """
    app_settings = settings or get_settings()
    embedding = embedding_provider or SentenceTransformerEmbeddingProvider(
        model_name=app_settings.embedding_model,
        device=app_settings.embedding_device,
    )
    dimensions = embedding.dimensions
    if dimensions <= 0:
        raise ValueError("Embedding provider dimensions must be positive")

    vectors = vector_store or ChromaVectorStore.from_persistent_directory(
        app_settings.chroma_persist_dir,
        collection_name=app_settings.chroma_collection,
        embedding_dimensions=dimensions,
    )

    ingestion_repository = MySQLPolicyIngestionRepository(session_scope_factory)
    evidence_repository = MySQLPolicyEvidenceRepository(
        session_scope_factory,
        approved_status=app_settings.policy_approved_status,
    )
    chunker = RecursiveChunker(
        chunk_size=app_settings.policy_chunk_size,
        overlap=app_settings.policy_chunk_overlap,
    )
    parser = DocumentParser()
    source_storage = PolicySourceStorage(
        source_root or app_settings.policy_source_root
    )
    ingestion = PolicyIngestionService(
        repository=ingestion_repository,
        parser=parser,
        chunker=chunker,
        embedding_provider=embedding,
        vector_store=vectors,
    )
    reindex = PolicyReindexService(
        repository=ingestion_repository,
        source_storage=source_storage,
        embedding_provider=embedding,
        vector_store=vectors,
    )
    retriever = PolicyRetriever(
        embedding_provider=embedding,
        vector_store=vectors,
        repository=evidence_repository,
        approved_status=app_settings.policy_approved_status,
    )
    return PolicyKnowledgeRuntime(
        embedding_provider=embedding,
        vector_store=vectors,
        source_storage=source_storage,
        ingestion_service=ingestion,
        reindex_service=reindex,
        retriever=retriever,
    )
