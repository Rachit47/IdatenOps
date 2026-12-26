"""Orchestrate policy parsing, MySQL persistence and vector indexing."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from idatenops.knowledge.embeddings import EmbeddingProvider
from idatenops.knowledge.indexing import (
    IndexablePolicyChunk,
    IndexingVectorStore,
    index_policy_chunks,
)
from idatenops.knowledge.ingestion.chunking import RecursiveChunker
from idatenops.knowledge.ingestion.hashing import sha256_bytes
from idatenops.knowledge.ingestion.models import IngestionResult, StoredIngestion
from idatenops.knowledge.ingestion.parser import DocumentParser


@dataclass(frozen=True, slots=True)
class NewPolicyChunk:
    """A parsed chunk before MySQL assigns its permanent identifiers."""

    chunk_index: int
    chunk_text: str
    section_title: str | None
    page_start: int | None
    page_end: int | None


class IngestionRepository(Protocol):
    """Persistence boundary for a single policy version and its chunks.

    ``save_document_and_chunks`` must use one database transaction. The
    approved schema has no ingestion-status field, so indexing state must not
    be stored by changing ``policy_documents.status``.
    """

    def save_document_and_chunks(
        self,
        *,
        document_code: str,
        title: str,
        version_label: str,
        source_name: str,
        content_sha256: str,
        chunks: Sequence[NewPolicyChunk],
    ) -> StoredIngestion: ...

    def mark_indexing_failed(
        self, *, policy_document_id: int, reason_code: str
    ) -> None: ...


class PolicyIngestionService:
    """Validate and persist policy text, then index its chunks in Chroma."""

    def __init__(
        self,
        *,
        repository: IngestionRepository,
        parser: DocumentParser,
        chunker: RecursiveChunker,
        embedding_provider: EmbeddingProvider,
        vector_store: IndexingVectorStore,
    ) -> None:
        self._repository = repository
        self._parser = parser
        self._chunker = chunker
        self._embedding_provider = embedding_provider
        self._vector_store = vector_store

    def ingest(
        self,
        *,
        filename: str,
        content: bytes,
        document_code: str,
        title: str,
        version_label: str,
        source_path: str | None = None,
        source_path_factory: Callable[[], str] | None = None,
        tenant_id: int | None = None,
        audience: str = "internal",
        embedding_model: str | None = None,
    ) -> IngestionResult:
        """Validate the source, persist it, and idempotently upsert its vectors.

        ``source_path_factory`` runs only after parsing and chunking succeed.
        This avoids retaining files that cannot produce usable policy text.
        """
        for label, value in (
            ("document_code", document_code),
            ("title", title),
            ("version_label", version_label),
        ):
            if not value or not value.strip():
                raise ValueError(f"{label} is required.")

        digest = sha256_bytes(content)
        parsed = self._parser.parse(filename, content)
        chunks = self._chunker.split(parsed)
        if not chunks:
            raise ValueError("Document produced no usable text chunks.")
        if source_path is not None and source_path_factory is not None:
            raise ValueError("Provide source_path or source_path_factory, not both.")

        retained_source_path = (
            source_path_factory()
            if source_path_factory is not None
            else source_path
        )
        repo_kwargs: dict[str, object] = {
            "document_code": document_code.strip(),
            "title": title.strip(),
            "version_label": version_label.strip(),
            "source_name": retained_source_path or filename,
            "content_sha256": digest,
            "chunks": tuple(
                NewPolicyChunk(
                    chunk_index=chunk.chunk_index,
                    chunk_text=chunk.chunk_text,
                    section_title=chunk.section_title,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
                )
                for chunk in chunks
            ),
        }
        if tenant_id is not None:
            repo_kwargs["tenant_id"] = tenant_id
        if audience.strip().casefold() != "internal":
            repo_kwargs["audience"] = audience.strip().casefold()
        if embedding_model and embedding_model.strip():
            repo_kwargs["embedding_model"] = embedding_model.strip()
        stored = self._repository.save_document_and_chunks(**repo_kwargs)

        # Re-index duplicates too. A prior attempt may have committed MySQL
        # rows but failed before Chroma upsert. Stable IDs make this retry safe.
        if not (
            len(stored.policy_chunk_ids)
            == len(chunks)
            == len(stored.vector_record_ids)
        ):
            self._mark_failed(stored.policy_document_id, "PERSISTENCE_RESULT_MISMATCH")
            raise RuntimeError("Repository returned mismatched chunk and vector IDs.")

        indexable = tuple(
            IndexablePolicyChunk(
                policy_chunk_id=stored.policy_chunk_ids[index],
                policy_document_id=stored.policy_document_id,
                vector_record_id=stored.vector_record_ids[index],
                chunk_text=chunks[index].chunk_text,
                document_code=document_code.strip(),
                version_label=version_label.strip(),
                section_title=chunks[index].section_title,
                page_start=chunks[index].page_start,
                page_end=chunks[index].page_end,
                tenant_id=tenant_id,
                audience=audience.strip().casefold(),
                embedding_model=embedding_model,
            )
            for index in range(len(chunks))
        )

        try:
            indexed = index_policy_chunks(
                indexable,
                embedding_provider=self._embedding_provider,
                vector_store=self._vector_store,
            )
        except Exception as exc:
            self._mark_failed(stored.policy_document_id, "VECTOR_INDEXING_FAILED")
            raise RuntimeError(
                "Policy text was saved, but vector indexing failed. "
                "Retry or reconcile this document."
            ) from exc

        return IngestionResult(
            policy_document_id=stored.policy_document_id,
            chunk_count=len(chunks),
            indexed_count=indexed.indexed_count,
            content_sha256=digest,
            duplicate=stored.duplicate,
        )

    def _mark_failed(self, document_id: int, reason_code: str) -> None:
        """Emit a safe failure signal without changing policy approval state."""
        try:
            self._repository.mark_indexing_failed(
                policy_document_id=document_id,
                reason_code=reason_code,
            )
        except Exception as exc:
            raise RuntimeError(
                "Indexing failed and the repository could not record the failure; "
                "manual reconciliation is required."
            ) from exc
