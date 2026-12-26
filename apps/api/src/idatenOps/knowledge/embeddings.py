"""Embedding provider contracts and an optional local Sentence Transformers adapter."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Protocol, runtime_checkable


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Creates document and query vectors in the same vector space."""

    @property
    def dimensions(self) -> int:
        """Return the fixed number of values in each vector."""
        ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed a batch of document chunks."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed one search query."""
        ...


def validate_embedding(
    embedding: Sequence[float], *, expected_dimensions: int
) -> list[float]:
    """Return a safe float list after checking shape and finite values."""

    if expected_dimensions <= 0:
        raise ValueError("Expected embedding dimensions must be positive.")
    if len(embedding) != expected_dimensions:
        raise ValueError("Embedding dimension does not match the configured model.")

    validated: list[float] = []
    for value in embedding:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Embedding values must be numeric.")
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Embedding values must be finite.")
        validated.append(number)
    return validated


class SentenceTransformerEmbeddingProvider:
    """Local embedding adapter; imports the optional package only when used.

    The default model is all-MiniLM-L6-v2 (384 dimensions). The first use may
    download model files unless they are already cached. In production, pin and
    pre-cache the exact model revision as part of deployment setup.
    """

    def __init__(
        self,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        *,
        device: str = "cpu",
        normalize_embeddings: bool = True,
    ) -> None:
        if not model_name.strip():
            raise ValueError("Embedding model name must not be empty.")
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "Install the optional 'sentence-transformers' dependency "
                "to use local embeddings."
            ) from exc

        self._model = SentenceTransformer(model_name, device=device)
        self._dimensions = int(self._model.get_sentence_embedding_dimension())
        if self._dimensions <= 0:
            raise RuntimeError("The embedding model returned invalid dimensions.")
        self._normalize = normalize_embeddings

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("Document texts must be non-empty strings.")
        vectors = self._model.encode(
            list(texts),
            normalize_embeddings=self._normalize,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [
            validate_embedding(vector.tolist(), expected_dimensions=self._dimensions)
            for vector in vectors
        ]

    def embed_query(self, text: str) -> list[float]:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Query text must be a non-empty string.")
        vector = self._model.encode(
            text,
            normalize_embeddings=self._normalize,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return validate_embedding(
            vector.tolist(), expected_dimensions=self._dimensions
        )
