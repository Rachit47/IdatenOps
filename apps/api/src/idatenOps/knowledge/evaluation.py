"""Dependency-free metrics and repeatable evaluation for policy retrieval."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence


@dataclass(frozen=True, slots=True)
class RetrievalCase:
    case_id: str
    query: str
    relevant_chunk_ids: frozenset[int]

    def __post_init__(self) -> None:
        if not self.case_id.strip() or not self.query.strip():
            raise ValueError("case_id and query must not be empty.")
        if not self.relevant_chunk_ids:
            raise ValueError("Each evaluation case needs at least one relevant chunk ID.")
        if any(chunk_id < 1 for chunk_id in self.relevant_chunk_ids):
            raise ValueError("Relevant chunk IDs must be positive.")


class RetrievalRunner(Protocol):
    def retrieve_ids(self, query: str, *, top_k: int) -> Sequence[int]: ...


def recall_at_k(retrieved: Sequence[int], relevant: frozenset[int], k: int) -> float:
    _validate_k(k)
    if not relevant:
        raise ValueError("Relevant chunk set must not be empty.")
    return len(set(retrieved[:k]) & relevant) / len(relevant)


def precision_at_k(retrieved: Sequence[int], relevant: frozenset[int], k: int) -> float:
    _validate_k(k)
    selected = list(retrieved[:k])
    if not selected:
        return 0.0
    return sum(chunk_id in relevant for chunk_id in selected) / len(selected)


def reciprocal_rank(retrieved: Sequence[int], relevant: frozenset[int]) -> float:
    return next((1.0 / rank for rank, chunk_id in enumerate(retrieved, 1) if chunk_id in relevant), 0.0)


def mean_reciprocal_rank(results: Sequence[tuple[Sequence[int], frozenset[int]]]) -> float:
    if not results:
        return 0.0
    return sum(reciprocal_rank(ids, relevant) for ids, relevant in results) / len(results)


def hit_rate_at_k(retrieved: Sequence[int], relevant: frozenset[int], k: int) -> float:
    _validate_k(k)
    return float(bool(set(retrieved[:k]) & relevant))


def _validate_k(k: int) -> None:
    if k < 1:
        raise ValueError("k must be positive.")


@dataclass(frozen=True, slots=True)
class CaseScore:
    case_id: str
    recall: float
    precision: float
    reciprocal_rank: float
    hit: float
    returned_count: int


@dataclass(frozen=True, slots=True)
class EvaluationReport:
    case_count: int
    k: int
    mean_recall: float
    mean_precision: float
    mrr: float
    hit_rate: float
    mean_returned_count: float
    case_scores: tuple[CaseScore, ...]


def evaluate_cases(
    cases: Sequence[RetrievalCase], runner: RetrievalRunner, *, k: int = 5
) -> EvaluationReport:
    """Run the same labelled questions and return comparable aggregate metrics."""
    _validate_k(k)
    if not cases:
        raise ValueError("Evaluation dataset must contain at least one case.")
    scores: list[CaseScore] = []
    for case in cases:
        retrieved = list(runner.retrieve_ids(case.query, top_k=k))[:k]
        if len(retrieved) != len(set(retrieved)):
            raise ValueError(f"Runner returned duplicate chunk IDs for case {case.case_id}.")
        scores.append(CaseScore(
            case_id=case.case_id,
            recall=recall_at_k(retrieved, case.relevant_chunk_ids, k),
            precision=precision_at_k(retrieved, case.relevant_chunk_ids, k),
            reciprocal_rank=reciprocal_rank(retrieved, case.relevant_chunk_ids),
            hit=hit_rate_at_k(retrieved, case.relevant_chunk_ids, k),
            returned_count=len(retrieved),
        ))
    count = len(scores)
    return EvaluationReport(
        case_count=count,
        k=k,
        mean_recall=sum(s.recall for s in scores) / count,
        mean_precision=sum(s.precision for s in scores) / count,
        mrr=sum(s.reciprocal_rank for s in scores) / count,
        hit_rate=sum(s.hit for s in scores) / count,
        mean_returned_count=sum(s.returned_count for s in scores) / count,
        case_scores=tuple(scores),
    )
