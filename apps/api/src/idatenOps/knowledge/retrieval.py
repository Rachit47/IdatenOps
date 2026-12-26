"""Policy retrieval with authoritative MySQL verification.

Chroma supplies candidate IDs and distances only. The repository must load
source rows from MySQL and apply the approved/current policy rules.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol, Sequence

from idatenops.knowledge.embeddings import EmbeddingProvider
from idatenops.knowledge.vector_store import (
    ALLOWED_POLICY_AUDIENCES,
    ChromaVectorStore,
    VectorSearchHit,
    build_policy_where_filter,
)


@dataclass(frozen=True, slots=True)
class PolicyEvidenceRecord:
    policy_chunk_id: int
    policy_document_id: int
    vector_record_id: str
    chunk_text: str
    document_code: str
    title: str
    version_label: str
    status: str
    effective_from: date | None
    effective_to: date | None
    section_title: str | None = None
    tenant_id: int | None = None
    audience: str = "internal"


class PolicyEvidenceRepository(Protocol):
    def get_by_vector_ids(
        self, vector_record_ids: Sequence[str], *, as_of: date
    ) -> Sequence[PolicyEvidenceRecord]:
        """Return rows joined from policy_chunks and policy_documents.

        The SQL implementation must filter status/effective dates. The service
        repeats the checks as defence in depth.
        """
        ...


class EvidenceReranker(Protocol):
    def rerank(
        self, query: str, candidates: Sequence["RetrievedEvidence"]
    ) -> Sequence["RetrievedEvidence"]: ...


@dataclass(frozen=True, slots=True)
class PolicyCitation:
    document_code: str
    title: str
    version_label: str
    section_title: str | None
    policy_chunk_id: int
    audience: str = "internal"


@dataclass(frozen=True, slots=True)
class RetrievedEvidence:
    citation: PolicyCitation
    chunk_text: str
    cosine_distance: float


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    query: str
    as_of: date
    evidence: tuple[RetrievedEvidence, ...]
    candidate_count: int
    verified_count: int
    no_evidence_reason: str | None


class PolicyRetriever:
    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider,
        vector_store: ChromaVectorStore,
        repository: PolicyEvidenceRepository,
        approved_status: str,
        reranker: EvidenceReranker | None = None,
    ) -> None:
        if not approved_status.strip():
            raise ValueError("Approved status must not be empty.")
        self._embeddings = embedding_provider
        self._vectors = vector_store
        self._repository = repository
        self._approved_status = approved_status.casefold()
        self._reranker = reranker

    def retrieve(
        self,
        query: str,
        *,
        as_of: date,
        top_k: int = 5,
        overfetch_factor: int = 4,
        tenant_id: int | None = None,
        allowed_audiences: frozenset[str] | Sequence[str] | None = None,
    ) -> RetrievalResult:
        if not query.strip():
            raise ValueError("Retrieval query must not be empty.")
        if top_k < 1 or top_k > 20:
            raise ValueError("top_k must be between 1 and 20.")
        if overfetch_factor < 1 or overfetch_factor > 10:
            raise ValueError("overfetch_factor must be between 1 and 10.")

        normalized_audiences: frozenset[str] | None = None
        if allowed_audiences is not None:
            normalized_audiences = frozenset(
                str(a).strip().casefold() for a in allowed_audiences if str(a).strip()
            )
            if not normalized_audiences or not normalized_audiences.issubset(ALLOWED_POLICY_AUDIENCES):
                raise ValueError("allowed_audiences must contain valid policy audiences.")

        where_filter = build_policy_where_filter(
            tenant_id=tenant_id,
            allowed_audiences=normalized_audiences,
        )
        query_vector = self._embeddings.embed_query(query)
        candidate_limit = min(100, top_k * overfetch_factor)
        if where_filter is not None:
            candidates = self._vectors.search(
                query_vector, limit=candidate_limit, where=where_filter
            )
        else:
            candidates = self._vectors.search(query_vector, limit=candidate_limit)
        if not candidates:
            return RetrievalResult(query, as_of, (), 0, 0, "no_vector_candidates")

        # Never trust Chroma metadata or copied document text as policy authority.
        ids = list(dict.fromkeys(hit.vector_record_id for hit in candidates))
        repo_kwargs: dict[str, object] = {"as_of": as_of}
        if tenant_id is not None:
            repo_kwargs["tenant_id"] = tenant_id
        if normalized_audiences is not None:
            repo_kwargs["allowed_audiences"] = normalized_audiences
        source_rows = self._repository.get_by_vector_ids(ids, **repo_kwargs)
        rows_by_vector_id = {row.vector_record_id: row for row in source_rows}
        if len(rows_by_vector_id) != len(source_rows):
            raise RuntimeError("Repository returned duplicate vector record IDs.")

        verified: list[RetrievedEvidence] = []
        seen_chunk_ids: set[int] = set()
        for hit in candidates:
            row = rows_by_vector_id.get(hit.vector_record_id)
            if row is None or not self._is_current_approved(
                row,
                as_of,
                tenant_id=tenant_id,
                allowed_audiences=normalized_audiences,
            ):
                continue
            if row.policy_chunk_id in seen_chunk_ids:
                continue
            seen_chunk_ids.add(row.policy_chunk_id)
            verified.append(
                RetrievedEvidence(
                    citation=PolicyCitation(
                        document_code=row.document_code,
                        title=row.title,
                        version_label=row.version_label,
                        section_title=row.section_title,
                        policy_chunk_id=row.policy_chunk_id,
                        audience=row.audience,
                    ),
                    chunk_text=row.chunk_text,
                    cosine_distance=hit.cosine_distance,
                )
            )

        # Keep vector order unless a separately tested reranker is configured.
        if self._reranker is not None and verified:
            original_ids = {item.citation.policy_chunk_id for item in verified}
            reranked = list(self._reranker.rerank(query, verified))
            reranked_ids = [item.citation.policy_chunk_id for item in reranked]
            if len(reranked_ids) != len(set(reranked_ids)) or set(reranked_ids) != original_ids:
                raise RuntimeError("Reranker returned duplicate or missing evidence; each input must appear exactly once.")
            verified = reranked

        selected = tuple(verified[:top_k])
        reason = None if selected else "no_current_approved_evidence"
        return RetrievalResult(
            query=query,
            as_of=as_of,
            evidence=selected,
            candidate_count=len(candidates),
            verified_count=len(verified),
            no_evidence_reason=reason,
        )

    def _is_current_approved(
        self,
        row: PolicyEvidenceRecord,
        as_of: date,
        *,
        tenant_id: int | None = None,
        allowed_audiences: frozenset[str] | None = None,
    ) -> bool:
        if row.status.casefold() != self._approved_status:
            return False
        if tenant_id is not None and row.tenant_id != tenant_id:
            return False
        if allowed_audiences is not None and row.audience.casefold() not in allowed_audiences:
            return False
        if row.effective_from is not None and row.effective_from > as_of:
            return False
        if row.effective_to is not None and row.effective_to < as_of:
            return False
        return True
