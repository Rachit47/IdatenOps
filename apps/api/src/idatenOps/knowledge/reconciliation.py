"""Read-only checks for MySQL policy vector IDs against Chroma."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence


class ExpectedVectorIdRepository(Protocol):
    def get_vector_record_ids(self, *, policy_document_id: int) -> Sequence[str]: ...


class ExistingVectorIdStore(Protocol):
    def existing_ids(self, vector_record_ids: Sequence[str]) -> Sequence[str]: ...


@dataclass(frozen=True, slots=True)
class VectorReconciliationReport:
    policy_document_id: int
    expected_count: int
    present_ids: tuple[str, ...]
    missing_ids: tuple[str, ...]

    @property
    def is_complete(self) -> bool:
        return not self.missing_ids


def reconcile_policy_vectors(
    *,
    policy_document_id: int,
    repository: ExpectedVectorIdRepository,
    vector_store: ExistingVectorIdStore,
) -> VectorReconciliationReport:
    """Compare authoritative MySQL IDs with Chroma; never mutates either store."""
    if isinstance(policy_document_id, bool) or policy_document_id <= 0:
        raise ValueError("policy_document_id must be positive.")
    expected = tuple(repository.get_vector_record_ids(policy_document_id=policy_document_id))
    if len(expected) != len(set(expected)) or any(not item for item in expected):
        raise RuntimeError("MySQL returned duplicate or empty vector record IDs.")
    present = tuple(vector_store.existing_ids(expected))
    if len(present) != len(set(present)) or not set(present).issubset(set(expected)):
        raise RuntimeError("Chroma returned duplicate or unexpected vector record IDs.")
    present_set = set(present)
    missing = tuple(item for item in expected if item not in present_set)
    return VectorReconciliationReport(
        policy_document_id=policy_document_id,
        expected_count=len(expected),
        present_ids=present,
        missing_ids=missing,
    )
