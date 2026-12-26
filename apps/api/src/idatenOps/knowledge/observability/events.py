"""Structured retrieval events that deliberately exclude user and policy text."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import StrEnum
from typing import Mapping


class RetrievalOutcome(StrEnum):
    FOUND = "found"
    NOT_FOUND = "not_found"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class RetrievalEvent:
    run_id: str
    outcome: RetrievalOutcome
    duration_ms: int
    candidate_count: int
    verified_count: int
    returned_count: int
    failure_code: str | None = None
    occurred_at: str = ""

    def __post_init__(self) -> None:
        if not self.run_id.strip():
            raise ValueError("run_id must not be empty.")
        if min(self.duration_ms, self.candidate_count, self.verified_count, self.returned_count) < 0:
            raise ValueError("Durations and counts cannot be negative.")
        if self.returned_count > self.verified_count:
            raise ValueError("returned_count cannot exceed verified_count.")
        if self.verified_count > self.candidate_count:
            raise ValueError("verified_count cannot exceed candidate_count.")
        if self.outcome is RetrievalOutcome.FAILED and not self.failure_code:
            raise ValueError("Failed events need a stable failure_code.")
        if not self.occurred_at:
            object.__setattr__(self, "occurred_at", datetime.now(timezone.utc).isoformat())

    def to_safe_dict(self) -> dict[str, object]:
        """Return only approved operational fields; never accept query/text/error details."""
        return asdict(self)


class RetrievalEventSink:
    """Small adapter boundary; wire this to the existing agent trace service later."""
    def record(self, event: RetrievalEvent) -> None:
        raise NotImplementedError


def safe_failure_code(error: Exception) -> str:
    """Map exception classes to stable codes without exposing exception messages."""
    name = type(error).__name__.casefold()
    if "timeout" in name:
        return "retrieval_timeout"
    if "connection" in name:
        return "retrieval_connection_error"
    return "retrieval_internal_error"
