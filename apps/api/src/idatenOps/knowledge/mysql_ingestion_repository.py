"""MySQL persistence for policy ingestion without changing the approved schema.

MySQL owns document/chunk text and stable vector IDs. Page provenance is passed
through to Chroma metadata by the indexing layer; it is not stored in MySQL.
"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import ContextManager
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from idatenops.knowledge.ingestion.models import (
    PolicyChunkForReindex,
    PolicyDocumentForReindex,
    StoredIngestion,
)
from idatenops.knowledge.reindexing import PolicyDocumentNotFoundError
from idatenops.knowledge.ingestion.service import IngestionRepository, NewPolicyChunk
from idatenops.knowledge.vector_store import ALLOWED_POLICY_AUDIENCES

logger = logging.getLogger(__name__)


class PolicyIngestionPersistenceError(RuntimeError):
    """A safe error raised when policy ingestion persistence fails."""


class PolicyVersionConflictError(PolicyIngestionPersistenceError):
    """The same policy code/version was submitted with different content."""


SessionScopeFactory = Callable[[], ContextManager[Session]]


def _database_session_scope() -> ContextManager[Session]:
    """Adapt the app's generator-based FastAPI session dependency."""
    from idatenops.infrastructure.database import get_db_session

    return contextmanager(get_db_session)()


def _stable_vector_id(
    document_code: str,
    version_label: str,
    digest: str,
    chunk_index: int,
    *,
    tenant_id: int | None = None,
) -> str:
    """Create a deterministic, delimiter-safe, tenant-isolated vector ID."""
    for field_name, field_value in (
        ("document_code", document_code),
        ("version_label", version_label),
    ):
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in field_value):
            raise ValueError(f"{field_name} must not contain control characters.")
    if tenant_id is not None and (
        isinstance(tenant_id, bool) or not isinstance(tenant_id, int) or tenant_id <= 0
    ):
        raise ValueError("tenant_id must be a positive integer.")
    identity = json.dumps(
        [tenant_id, document_code, version_label, digest.lower(), chunk_index],
        separators=(",", ":"),
    )
    return f"policy-{uuid5(NAMESPACE_URL, identity).hex}"


class MySQLPolicyIngestionRepository(IngestionRepository):
    """Persist policy documents and chunks using the existing MySQL schema.

    A policy starts in `draft`; approval remains a separate business action.
    The unique `(document_code, version_label)` key is the final concurrency
    guard. Same-version/same-content retries return the original IDs.
    """

    def __init__(self, session_scope_factory: SessionScopeFactory | None = None) -> None:
        self._session_scope_factory = session_scope_factory or _database_session_scope

    def save_document_and_chunks(
        self,
        *,
        document_code: str,
        title: str,
        version_label: str,
        source_name: str,
        content_sha256: str,
        chunks: tuple[NewPolicyChunk, ...] | list[NewPolicyChunk],
        tenant_id: int | None = None,
        audience: str = "internal",
        embedding_model: str | None = None,
        embedding_dimensions: int | None = None,
    ) -> StoredIngestion:
        document_code = self._required(document_code, "document_code", 100)
        title = self._required(title, "title", 200)
        version_label = self._required(version_label, "version_label", 40)
        source_name = self._required(source_name, "source_name", 500)
        normalized_audience = audience.strip().casefold()
        if normalized_audience not in ALLOWED_POLICY_AUDIENCES:
            raise ValueError(f"Unsupported policy audience: {audience!r}")
        if tenant_id is not None and (isinstance(tenant_id, bool) or tenant_id <= 0):
            raise ValueError("tenant_id must be a positive integer when provided.")
        if not re.fullmatch(r"[a-fA-F0-9]{64}", content_sha256 or ""):
            raise ValueError("content_sha256 must be a 64-character SHA-256 hex digest.")
        if not chunks:
            raise ValueError("At least one policy chunk is required.")
        self._validate_chunks(chunks)

        use_v2_schema = (
            tenant_id is not None
            or normalized_audience != "internal"
            or embedding_model is not None
            or embedding_dimensions is not None
        )

        try:
            with self._session_scope_factory() as session:
                with session.begin():
                    existing = self._find_document(
                        session, document_code, version_label, tenant_id=tenant_id
                    )
                    if existing is not None:
                        return self._existing_result(session, existing, content_sha256)

                    insert_document = text("""
                        INSERT INTO policy_documents (
                            tenant_id, document_code, title, version_label, source_path,
                            content_sha256, status, audience
                        ) VALUES (
                            :tenant_id, :document_code, :title, :version_label, :source_path,
                            :content_sha256, 'draft', :audience
                        )
                    """)
                    doc_params = {
                        "tenant_id": tenant_id,
                        "document_code": document_code,
                        "title": title,
                        "version_label": version_label,
                        "source_path": source_name,
                        "content_sha256": content_sha256.lower(),
                        "audience": normalized_audience,
                    }
                    result = session.execute(insert_document, doc_params)
                    document_id = result.lastrowid
                    if not isinstance(document_id, int) or document_id <= 0:
                        raise PolicyIngestionPersistenceError("MySQL did not return a policy document ID.")

                    if use_v2_schema:
                        insert_chunk = text("""
                            INSERT INTO policy_chunks (
                                policy_document_id, chunk_index, section_title,
                                page_start, page_end, chunk_text, vector_record_id,
                                embedding_model, embedding_dimensions
                            ) VALUES (
                                :document_id, :chunk_index, :section_title,
                                :page_start, :page_end, :chunk_text, :vector_record_id,
                                :embedding_model, :embedding_dimensions
                            )
                        """)
                    else:
                        insert_chunk = text("""
                            INSERT INTO policy_chunks (
                                policy_document_id, chunk_index, section_title,
                                chunk_text, vector_record_id
                            ) VALUES (
                                :document_id, :chunk_index, :section_title,
                                :chunk_text, :vector_record_id
                            )
                        """)
                    chunk_ids: list[int] = []
                    vector_ids: list[str] = []
                    for chunk in chunks:
                        vector_id = _stable_vector_id(
                            document_code,
                            version_label,
                            content_sha256.lower(),
                            chunk.chunk_index,
                            tenant_id=tenant_id,
                        )
                        chunk_params = {
                            "document_id": document_id,
                            "chunk_index": chunk.chunk_index,
                            "section_title": chunk.section_title,
                            "chunk_text": chunk.chunk_text,
                            "vector_record_id": vector_id,
                        }
                        if use_v2_schema:
                            chunk_params["page_start"] = chunk.page_start
                            chunk_params["page_end"] = chunk.page_end
                            chunk_params["embedding_model"] = embedding_model
                            chunk_params["embedding_dimensions"] = embedding_dimensions
                        chunk_result = session.execute(insert_chunk, chunk_params)
                        chunk_id = chunk_result.lastrowid
                        if not isinstance(chunk_id, int) or chunk_id <= 0:
                            raise PolicyIngestionPersistenceError("MySQL did not return a policy chunk ID.")
                        chunk_ids.append(chunk_id)
                        vector_ids.append(vector_id)
                    return StoredIngestion(
                        policy_document_id=document_id,
                        policy_chunk_ids=tuple(chunk_ids),
                        vector_record_ids=tuple(vector_ids),
                        duplicate=False,
                    )
        except PolicyIngestionPersistenceError:
            raise
        except IntegrityError as exc:
            # A concurrent insert may have won the unique document-version key.
            duplicate = self._resolve_race(
                document_code, version_label, content_sha256, tenant_id=tenant_id
            )
            if duplicate is not None:
                return duplicate
            raise PolicyIngestionPersistenceError(
                "Policy ingestion conflicted with an existing database record."
            ) from exc
        except SQLAlchemyError as exc:
            raise PolicyIngestionPersistenceError("Could not save policy document and chunks in MySQL.") from exc

    def get_vector_record_ids(
        self,
        *,
        policy_document_id: int,
        tenant_id: int | None = None,
    ) -> tuple[str, ...]:
        """Return the authoritative vector IDs recorded for one policy document."""
        if isinstance(policy_document_id, bool) or policy_document_id <= 0:
            raise ValueError("policy_document_id must be positive.")
        if tenant_id is not None and (
            isinstance(tenant_id, bool) or not isinstance(tenant_id, int) or tenant_id <= 0
        ):
            raise ValueError("tenant_id must be a positive integer.")
        try:
            with self._session_scope_factory() as session:
                if tenant_id is not None:
                    rows = session.execute(text("""
                        SELECT pc.vector_record_id
                        FROM policy_chunks AS pc
                        JOIN policy_documents AS pd
                          ON pd.policy_document_id = pc.policy_document_id
                        WHERE pc.policy_document_id = :document_id
                          AND pd.tenant_id = :tenant_id
                        ORDER BY pc.chunk_index
                    """), {"document_id": policy_document_id, "tenant_id": tenant_id}).scalars().all()
                else:
                    rows = session.execute(text("""
                        SELECT vector_record_id
                        FROM policy_chunks
                        WHERE policy_document_id = :document_id
                        ORDER BY chunk_index
                    """), {"document_id": policy_document_id}).scalars().all()
                return tuple(str(value) for value in rows if value)
        except SQLAlchemyError as exc:
            raise PolicyIngestionPersistenceError(
                "Could not load the policy vector IDs for reconciliation."
            ) from exc

    def get_document_for_reindex(
        self,
        *,
        policy_document_id: int,
        tenant_id: int | None = None,
    ) -> PolicyDocumentForReindex:
        """Load source metadata and stored chunk text from authoritative MySQL."""
        if isinstance(policy_document_id, bool) or policy_document_id <= 0:
            raise ValueError("policy_document_id must be positive.")
        if tenant_id is not None and (
            isinstance(tenant_id, bool) or not isinstance(tenant_id, int) or tenant_id <= 0
        ):
            raise ValueError("tenant_id must be a positive integer.")
        try:
            with self._session_scope_factory() as session:
                rows = session.execute(text("""
                    SELECT
                        pd.policy_document_id,
                        pd.tenant_id,
                        pd.document_code,
                        pd.title,
                        pd.version_label,
                        pd.source_path,
                        pd.content_sha256,
                        pd.audience,
                        pc.policy_chunk_id,
                        pc.chunk_index,
                        pc.chunk_text,
                        pc.section_title,
                        pc.page_start,
                        pc.page_end,
                        pc.vector_record_id
                    FROM policy_documents AS pd
                    LEFT JOIN policy_chunks AS pc
                        ON pc.policy_document_id = pd.policy_document_id
                    WHERE pd.policy_document_id = :document_id
                      AND (:tenant_id IS NULL OR pd.tenant_id = :tenant_id)
                    ORDER BY pc.chunk_index
                """), {"document_id": policy_document_id, "tenant_id": tenant_id}).mappings().all()
        except SQLAlchemyError as exc:
            raise PolicyIngestionPersistenceError(
                "Could not load the policy source and chunks for re-indexing."
            ) from exc

        if not rows:
            raise PolicyDocumentNotFoundError("Policy document was not found.")

        first = rows[0]
        chunks: list[PolicyChunkForReindex] = []
        for row in rows:
            if row["policy_chunk_id"] is None:
                continue
            if not row["vector_record_id"]:
                raise PolicyIngestionPersistenceError(
                    "A stored policy chunk has no vector record ID."
                )
            chunks.append(
                PolicyChunkForReindex(
                    policy_chunk_id=int(row["policy_chunk_id"]),
                    chunk_index=int(row["chunk_index"]),
                    chunk_text=str(row["chunk_text"]),
                    section_title=(
                        str(row["section_title"])
                        if row["section_title"] is not None else None
                    ),
                    vector_record_id=str(row["vector_record_id"]),
                    page_start=(
                        int(row["page_start"])
                        if row.get("page_start") is not None else None
                    ),
                    page_end=(
                        int(row["page_end"])
                        if row.get("page_end") is not None else None
                    ),
                )
            )

        return PolicyDocumentForReindex(
            policy_document_id=int(first["policy_document_id"]),
            document_code=str(first["document_code"]),
            title=str(first["title"]),
            version_label=str(first["version_label"]),
            source_path=str(first["source_path"]),
            content_sha256=(
                str(first["content_sha256"])
                if first["content_sha256"] is not None else None
            ),
            chunks=tuple(chunks),
            tenant_id=(
                int(first["tenant_id"])
                if first.get("tenant_id") is not None else None
            ),
            audience=str(first.get("audience") or "internal"),
        )

    def mark_indexing_failed(self, *, policy_document_id: int, reason_code: str) -> None:
        """Emit a safe operational event without corrupting policy approval state.

        The approved schema has no ingestion-status column or ingestion-job
        table. We must not misuse `policy_documents.status` for indexing state.
        Reconciliation uses MySQL vector IDs against Chroma's stored IDs.
        """
        if isinstance(policy_document_id, bool) or policy_document_id <= 0:
            raise ValueError("policy_document_id must be positive.")
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", reason_code or ""):
            raise ValueError("reason_code must be a stable uppercase code.")
        logger.error(
            "policy_vector_indexing_failed",
            extra={"policy_document_id": policy_document_id, "reason_code": reason_code},
        )

    @staticmethod
    def _required(value: str, field: str, max_length: int) -> str:
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_length:
            raise ValueError(f"{field} must contain 1 to {max_length} characters.")
        cleaned = value.strip()
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            raise ValueError(f"{field} must not contain control characters.")
        return cleaned

    @staticmethod
    def _validate_chunks(chunks: tuple[NewPolicyChunk, ...] | list[NewPolicyChunk]) -> None:
        indexes = [chunk.chunk_index for chunk in chunks]
        if indexes != list(range(len(chunks))):
            raise ValueError("Chunk indexes must be contiguous and start at zero.")
        for chunk in chunks:
            if not chunk.chunk_text.strip():
                raise ValueError("Policy chunk text cannot be empty.")
            if chunk.page_start is not None and chunk.page_start < 1:
                raise ValueError("page_start must be a positive page number.")
            if chunk.page_end is not None and chunk.page_end < 1:
                raise ValueError("page_end must be a positive page number.")
            if (chunk.page_start is None) != (chunk.page_end is None):
                raise ValueError("Page provenance must provide both page_start and page_end.")
            if chunk.page_start is not None and chunk.page_end < chunk.page_start:
                raise ValueError("page_end cannot be before page_start.")

    @staticmethod
    def _find_document(
        session: Session,
        document_code: str,
        version_label: str,
        *,
        tenant_id: int | None = None,
    ):
        if tenant_id is not None:
            return session.execute(text("""
                SELECT policy_document_id, content_sha256
                FROM policy_documents
                WHERE tenant_id = :tenant_id
                  AND document_code = :document_code
                  AND version_label = :version_label
            """), {
                "tenant_id": tenant_id,
                "document_code": document_code,
                "version_label": version_label,
            }).mappings().one_or_none()
        return session.execute(text("""
            SELECT policy_document_id, content_sha256
            FROM policy_documents
            WHERE tenant_id IS NULL
              AND document_code = :document_code
              AND version_label = :version_label
        """), {"document_code": document_code, "version_label": version_label}).mappings().one_or_none()

    def _existing_result(self, session: Session, existing, digest: str) -> StoredIngestion:
        stored_digest = existing["content_sha256"]
        if (stored_digest or "").lower() != digest.lower():
            raise PolicyVersionConflictError(
                "This policy code and version already exist with different content. Use a new version label."
            )
        rows = session.execute(text("""
            SELECT policy_chunk_id, vector_record_id
            FROM policy_chunks
            WHERE policy_document_id = :document_id
            ORDER BY chunk_index
        """), {"document_id": existing["policy_document_id"]}).mappings().all()
        if not rows or any(not row["vector_record_id"] for row in rows):
            raise PolicyIngestionPersistenceError(
                "The existing policy version has incomplete chunk records and needs reconciliation."
            )
        return StoredIngestion(
            policy_document_id=int(existing["policy_document_id"]),
            policy_chunk_ids=tuple(int(row["policy_chunk_id"]) for row in rows),
            vector_record_ids=tuple(str(row["vector_record_id"]) for row in rows),
            duplicate=True,
        )

    def _resolve_race(
        self,
        document_code: str,
        version_label: str,
        digest: str,
        *,
        tenant_id: int | None = None,
    ) -> StoredIngestion | None:
        try:
            with self._session_scope_factory() as session:
                existing = self._find_document(
                    session, document_code, version_label, tenant_id=tenant_id
                )
                if existing is None:
                    return None
                return self._existing_result(session, existing, digest)
        except PolicyIngestionPersistenceError:
            raise
        except SQLAlchemyError as exc:
            raise PolicyIngestionPersistenceError(
                "Could not verify the policy version after a database conflict."
            ) from exc
