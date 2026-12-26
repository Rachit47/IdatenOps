"""ChromaDB adapter for storing and searching policy chunk vectors.

MySQL remains authoritative for document status, versions, dates and source
content. This adapter stores a searchable copy and must never decide policy
validity by itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, Sequence

from idatenops.knowledge.embeddings import validate_embedding

VECTOR_METADATA_SCHEMA_VERSION = 2
ALLOWED_POLICY_AUDIENCES: frozenset[str] = frozenset({
    "internal",
    "customer_public",
    "both",
})


def policy_collection_name(base_name: str, *, tenant_id: int | None = None) -> str:
    """Return a validated Chroma collection name, optionally isolated per tenant."""
    cleaned = base_name.strip()
    if not cleaned:
        raise ValueError("Chroma collection name must not be empty.")
    if tenant_id is None:
        return cleaned
    if isinstance(tenant_id, bool) or tenant_id <= 0:
        raise ValueError("tenant_id must be a positive integer.")
    return f"{cleaned}_t{tenant_id}"


def build_policy_where_filter(
    *,
    tenant_id: int | None = None,
    allowed_audiences: Sequence[str] | frozenset[str] | None = None,
) -> dict[str, Any] | None:
    """Build a Chroma metadata filter enforcing tenant and audience boundaries."""
    clauses: list[dict[str, Any]] = []
    if tenant_id is not None:
        if isinstance(tenant_id, bool) or tenant_id <= 0:
            raise ValueError("tenant_id must be a positive integer.")
        clauses.append({"tenant_id": tenant_id})
    if allowed_audiences is not None:
        normalized = sorted({str(a).strip().casefold() for a in allowed_audiences if str(a).strip()})
        if not normalized:
            raise ValueError("allowed_audiences must not be empty when provided.")
        invalid = [a for a in normalized if a not in ALLOWED_POLICY_AUDIENCES]
        if invalid:
            raise ValueError(f"Invalid policy audience values: {invalid}")
        if len(normalized) == 1:
            clauses.append({"audience": normalized[0]})
        else:
            clauses.append({"audience": {"$in": normalized}})
    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


@dataclass(frozen=True, slots=True)
class VectorRecord:
    vector_record_id: str
    document: str
    embedding: Sequence[float]
    metadata: dict[str, str | int | float | bool]


@dataclass(frozen=True, slots=True)
class VectorSearchHit:
    vector_record_id: str
    document: str
    metadata: dict[str, Any]
    cosine_distance: float


class ChromaCollection(Protocol):
    """Small subset of the Chroma collection API used by this adapter."""

    metadata: dict[str, Any] | None

    def upsert(self, **kwargs: Any) -> Any: ...
    def query(self, **kwargs: Any) -> dict[str, Any]: ...
    def delete(self, **kwargs: Any) -> Any: ...
    def get(self, **kwargs: Any) -> dict[str, Any]: ...


class ChromaVectorStore:
    """Store explicit embeddings in a persistent Chroma collection."""

    def __init__(
        self,
        collection: ChromaCollection,
        *,
        embedding_dimensions: int,
    ) -> None:
        if embedding_dimensions <= 0:
            raise ValueError("Embedding dimensions must be positive.")
        self._collection = collection
        self._dimensions = embedding_dimensions
        metadata = getattr(collection, "metadata", None) or {}
        metric = metadata.get("hnsw:space")
        if metric is not None and metric != "cosine":
            raise ValueError("Chroma collection must use cosine distance.")

    @classmethod
    def from_persistent_directory(
        cls,
        persist_directory: str,
        *,
        collection_name: str,
        embedding_dimensions: int,
    ) -> "ChromaVectorStore":
        """Create a persistent collection, loading Chroma only when requested."""

        if not persist_directory.strip():
            raise ValueError("Chroma persist directory must not be empty.")
        if not collection_name.strip():
            raise ValueError("Chroma collection name must not be empty.")
        try:
            import chromadb
        except ImportError as exc:
            raise RuntimeError(
                "Install the optional 'chromadb' dependency to use vector storage."
            ) from exc

        client = chromadb.PersistentClient(path=persist_directory)
        collection = client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        return cls(collection, embedding_dimensions=embedding_dimensions)

    def upsert(self, records: Sequence[VectorRecord]) -> None:
        if not records:
            return

        ids: list[str] = []
        documents: list[str] = []
        embeddings: list[list[float]] = []
        metadatas: list[dict[str, str | int | float | bool]] = []
        seen_ids: set[str] = set()

        for record in records:
            record_id = record.vector_record_id.strip()
            if not record_id:
                raise ValueError("Vector record IDs must not be empty.")
            if record_id in seen_ids:
                raise ValueError("A vector record ID appears more than once in the batch.")
            seen_ids.add(record_id)
            if not record.document.strip():
                raise ValueError("Vector documents must not be empty.")
            if not record.metadata:
                raise ValueError("Vector metadata must not be empty.")
            for key, value in record.metadata.items():
                if not key or isinstance(value, (dict, list, tuple, set)) or value is None:
                    raise ValueError("Chroma metadata must use non-empty keys and scalar values.")
                if isinstance(value, float) and (value != value or abs(value) == float("inf")):
                    raise ValueError("Chroma metadata numbers must be finite.")
            ids.append(record_id)
            documents.append(record.document)
            embeddings.append(
                validate_embedding(
                    record.embedding, expected_dimensions=self._dimensions
                )
            )
            metadatas.append(dict(record.metadata))

        self._collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas,
        )

    def search(
        self,
        query_embedding: Sequence[float],
        *,
        limit: int = 5,
        where: dict[str, Any] | None = None,
    ) -> list[VectorSearchHit]:
        if isinstance(limit, bool) or limit < 1 or limit > 100:
            raise ValueError("Search limit must be between 1 and 100.")
        if where is not None and (not isinstance(where, dict) or not where):
            raise ValueError("Chroma 'where' filter must be a non-empty dict when provided.")
        query_vector = validate_embedding(
            query_embedding, expected_dimensions=self._dimensions
        )
        query_kwargs: dict[str, Any] = {
            "query_embeddings": [query_vector],
            "n_results": limit,
            "include": ["documents", "metadatas", "distances"],
        }
        if where is not None:
            query_kwargs["where"] = where
        result = self._collection.query(**query_kwargs)

        ids = _first_query_list(result, "ids")
        documents = _first_query_list(result, "documents")
        metadatas = _first_query_list(result, "metadatas")
        distances = _first_query_list(result, "distances")
        lengths = {len(ids), len(documents), len(metadatas), len(distances)}
        if len(lengths) != 1:
            raise RuntimeError("Chroma returned mismatched search result fields.")

        hits: list[VectorSearchHit] = []
        for record_id, document, metadata, distance in zip(
            ids, documents, metadatas, distances, strict=True
        ):
            if not isinstance(record_id, str) or not isinstance(document, str):
                raise RuntimeError("Chroma returned an invalid record shape.")
            if not isinstance(metadata, dict) or not isinstance(distance, (int, float)):
                raise RuntimeError("Chroma returned invalid metadata or distance.")
            numeric_distance = float(distance)
            if numeric_distance < 0 or numeric_distance > 2:
                raise RuntimeError("Chroma returned an invalid cosine distance.")
            hits.append(
                VectorSearchHit(
                    vector_record_id=record_id,
                    document=document,
                    metadata=metadata,
                    cosine_distance=numeric_distance,
                )
            )
        return hits

    def existing_ids(self, vector_record_ids: Sequence[str]) -> tuple[str, ...]:
        """Return which requested IDs currently exist in Chroma."""
        ids = [record_id.strip() for record_id in vector_record_ids]
        if any(not record_id for record_id in ids):
            raise ValueError("Vector record IDs must not be empty.")
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate vector record IDs are not allowed.")
        if not ids:
            return ()
        result = self._collection.get(ids=ids, include=[])
        found = result.get("ids")
        if not isinstance(found, list) or any(not isinstance(item, str) for item in found):
            raise RuntimeError("Chroma returned an invalid ID lookup result.")
        requested = set(ids)
        if any(item not in requested for item in found):
            raise RuntimeError("Chroma returned an ID that was not requested.")
        return tuple(found)

    def delete(self, vector_record_ids: Sequence[str]) -> None:
        ids = [record_id.strip() for record_id in vector_record_ids]
        if any(not record_id for record_id in ids):
            raise ValueError("Vector record IDs must not be empty.")
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate vector record IDs are not allowed.")
        if ids:
            self._collection.delete(ids=ids)


def _first_query_list(result: dict[str, Any], key: str) -> list[Any]:
    """Validate and unwrap Chroma's one-query nested result format."""

    value = result.get(key)
    if not isinstance(value, list) or len(value) != 1 or not isinstance(value[0], list):
        raise RuntimeError(f"Chroma returned an invalid '{key}' result shape.")
    return value[0]
