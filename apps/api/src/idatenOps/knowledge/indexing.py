"""Create embeddings and upsert prepared policy chunks into ChromaDB."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence

from idatenops.knowledge.embeddings import EmbeddingProvider, validate_embedding
from idatenops.knowledge.vector_store import (
    ALLOWED_POLICY_AUDIENCES,
    VECTOR_METADATA_SCHEMA_VERSION,
    ChromaVectorStore,
    VectorRecord,
)


@dataclass(frozen=True, slots=True)
class IndexablePolicyChunk:
    """Chunk data required for vector indexing; IDs come from MySQL."""

    policy_chunk_id: int
    policy_document_id: int
    vector_record_id: str
    chunk_text: str
    document_code: str
    version_label: str
    section_title: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    tenant_id: int | None = None
    audience: str = "internal"
    embedding_model: str | None = None


class IndexingVectorStore(Protocol):
    def upsert(self, records: Sequence[VectorRecord]) -> None: ...


@dataclass(frozen=True, slots=True)
class IndexingResult:
    indexed_count: int
    vector_record_ids: tuple[str, ...]


def index_policy_chunks(
    chunks: Sequence[IndexablePolicyChunk],
    *,
    embedding_provider: EmbeddingProvider,
    vector_store: IndexingVectorStore,
) -> IndexingResult:
    """Embed a batch and upsert it; this function does not change MySQL status.

    Draft and approved documents may both be indexed. This is only a search
    layer: retrieval must verify approval and effective dates from MySQL before
    any chunk can become evidence. Repeated upserts are safe with stable IDs.
    """

    if not chunks:
        return IndexingResult(indexed_count=0, vector_record_ids=())

    seen_ids: set[str] = set()
    texts: list[str] = []
    for chunk in chunks:
        if chunk.policy_chunk_id <= 0 or chunk.policy_document_id <= 0:
            raise ValueError("Policy chunk and document IDs must be positive.")
        if not chunk.vector_record_id.strip():
            raise ValueError("Every chunk needs a vector record ID.")
        if chunk.vector_record_id in seen_ids:
            raise ValueError("Duplicate vector record IDs in indexing batch.")
        seen_ids.add(chunk.vector_record_id)
        if not chunk.chunk_text.strip():
            raise ValueError("Policy chunk text must not be empty.")
        if not chunk.document_code.strip() or not chunk.version_label.strip():
            raise ValueError("Document code and version are required.")
        if chunk.tenant_id is not None and (isinstance(chunk.tenant_id, bool) or chunk.tenant_id <= 0):
            raise ValueError("tenant_id must be a positive integer when provided.")
        normalized_audience = chunk.audience.strip().casefold()
        if normalized_audience not in ALLOWED_POLICY_AUDIENCES:
            raise ValueError(f"Unsupported policy audience: {chunk.audience!r}")
        texts.append(chunk.chunk_text)

    embeddings = embedding_provider.embed_documents(texts)
    if len(embeddings) != len(chunks):
        raise RuntimeError("Embedding provider returned the wrong number of vectors.")
    expected_dimensions = embedding_provider.dimensions
    if expected_dimensions <= 0:
        raise RuntimeError("Embedding provider reported invalid dimensions.")

    records = []
    for chunk, embedding in zip(chunks, embeddings, strict=True):
        validated_embedding = validate_embedding(
            embedding,
            expected_dimensions=expected_dimensions,
        )
        metadata: dict[str, str | int | float | bool] = {
            "metadata_schema_version": VECTOR_METADATA_SCHEMA_VERSION,
            "policy_chunk_id": chunk.policy_chunk_id,
            "policy_document_id": chunk.policy_document_id,
            "document_code": chunk.document_code,
            "version_label": chunk.version_label,
            "audience": chunk.audience.strip().casefold(),
        }
        if chunk.tenant_id is not None:
            metadata["tenant_id"] = chunk.tenant_id
        if chunk.embedding_model and chunk.embedding_model.strip():
            metadata["embedding_model"] = chunk.embedding_model.strip()
        if chunk.section_title:
            metadata["section_title"] = chunk.section_title
        # Page provenance is mirrored in Chroma metadata and persisted in MySQL (migration 003).
        if chunk.page_start is not None and chunk.page_end is not None:
            if chunk.page_start < 1 or chunk.page_end < chunk.page_start:
                raise ValueError("Chunk page provenance is invalid.")
            metadata["page_start"] = chunk.page_start
            metadata["page_end"] = chunk.page_end
        elif chunk.page_start is not None or chunk.page_end is not None:
            raise ValueError("Page provenance must include both page_start and page_end.")
        records.append(
            VectorRecord(
                vector_record_id=chunk.vector_record_id,
                document=chunk.chunk_text,
                embedding=validated_embedding,
                metadata=metadata,
            )
        )

    vector_store.upsert(records)
    return IndexingResult(
        indexed_count=len(records),
        vector_record_ids=tuple(record.vector_record_id for record in records),
    )
