"""Rebuild missing or stale Chroma vectors from authoritative MySQL rows.

The original source file is re-read and checked against its stored SHA-256.
MySQL chunk text and IDs remain authoritative; Chroma is rebuilt with stable IDs.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from idatenops.knowledge.embeddings import EmbeddingProvider
from idatenops.knowledge.indexing import IndexablePolicyChunk, index_policy_chunks
from idatenops.knowledge.ingestion.hashing import sha256_bytes
from idatenops.knowledge.ingestion.models import PolicyDocumentForReindex
from idatenops.knowledge.ingestion.source_storage import (
    PolicySourceStorage,
    PolicySourceStorageError,
)
from idatenops.knowledge.vector_store import ChromaVectorStore


class PolicyReindexError(RuntimeError):
    """Base error for a policy re-index operation."""


class PolicyDocumentNotFoundError(PolicyReindexError):
    """The requested policy document does not exist in MySQL."""


class PolicySourceUnavailableError(PolicyReindexError):
    """The retained source file cannot be safely read."""


class PolicySourceIntegrityError(PolicyReindexError):
    """The retained source bytes do not match the MySQL content hash."""


class PolicyReindexRepository(Protocol):
    def get_document_for_reindex(
        self, *, policy_document_id: int
    ) -> PolicyDocumentForReindex: ...


@dataclass(frozen=True, slots=True)
class PolicyReindexResult:
    policy_document_id: int
    indexed_count: int
    vector_record_ids: tuple[str, ...]
    content_sha256: str


class PolicyReindexService:
    """Rebuild every vector for one policy without changing policy approval."""

    def __init__(
        self,
        *,
        repository: PolicyReindexRepository,
        source_storage: PolicySourceStorage,
        embedding_provider: EmbeddingProvider,
        vector_store: ChromaVectorStore,
    ) -> None:
        self._repository = repository
        self._source_storage = source_storage
        self._embedding_provider = embedding_provider
        self._vector_store = vector_store

    def reindex(
        self,
        *,
        policy_document_id: int,
        embedding_model: str | None = None,
    ) -> PolicyReindexResult:
        if isinstance(policy_document_id, bool) or policy_document_id <= 0:
            raise ValueError("policy_document_id must be a positive integer.")

        document = self._repository.get_document_for_reindex(
            policy_document_id=policy_document_id
        )
        if not document.content_sha256:
            raise PolicySourceIntegrityError(
                "The policy has no stored content hash and cannot be re-indexed safely."
            )
        if not document.chunks:
            raise PolicyReindexError(
                "The policy has no stored chunks and needs ingestion repair."
            )

        try:
            source_bytes = self._source_storage.read(document.source_path)
        except (ValueError, PolicySourceStorageError) as exc:
            raise PolicySourceUnavailableError(
                "The retained policy source is unavailable or invalid."
            ) from exc

        actual_hash = sha256_bytes(source_bytes)
        if actual_hash.casefold() != document.content_sha256.casefold():
            raise PolicySourceIntegrityError(
                "The retained source does not match the policy content hash."
            )

        # MySQL stores the exact chunk text, stable vector IDs, tenant/audience,
        # and (after migration 003) page provenance. Re-index from those rows
        # instead of re-running the parser or chunker.
        indexable: list[IndexablePolicyChunk] = []
        for stored in document.chunks:
            indexable.append(
                IndexablePolicyChunk(
                    policy_chunk_id=stored.policy_chunk_id,
                    policy_document_id=document.policy_document_id,
                    vector_record_id=stored.vector_record_id,
                    chunk_text=stored.chunk_text,
                    document_code=document.document_code,
                    version_label=document.version_label,
                    section_title=stored.section_title,
                    page_start=stored.page_start,
                    page_end=stored.page_end,
                    tenant_id=document.tenant_id,
                    audience=document.audience,
                    embedding_model=embedding_model,
                )
            )

        result = index_policy_chunks(
            tuple(indexable),
            embedding_provider=self._embedding_provider,
            vector_store=self._vector_store,
        )
        return PolicyReindexResult(
            policy_document_id=document.policy_document_id,
            indexed_count=result.indexed_count,
            vector_record_ids=result.vector_record_ids,
            content_sha256=actual_hash,
        )
