"""Evaluate Savitar's proposal decisions against a labelled lead-recovery set.

This module is deliberately deterministic. It scores recorded outputs; it does
not ask an LLM to grade another LLM and does not change business data.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Literal, Mapping, Sequence

ExpectedDecision = Literal["follow_up", "test_drive", "no_proposal"]
ActualDecision = Literal["follow_up", "test_drive", "no_proposal"]


@dataclass(frozen=True, slots=True)
class DecisionEvaluationCase:
    case_id: str
    expected: ExpectedDecision
    allowed_activity_ids: frozenset[int]
    required_policy_chunk_ids: frozenset[int] = frozenset()

    def __post_init__(self) -> None:
        if not self.case_id.strip():
            raise ValueError("case_id cannot be empty")
        if self.expected not in {"follow_up", "test_drive", "no_proposal"}:
            raise ValueError("Unsupported expected decision")
        if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in self.allowed_activity_ids):
            raise ValueError("activity IDs must be positive")
        if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in self.required_policy_chunk_ids):
            raise ValueError("policy chunk IDs must be positive")


@dataclass(frozen=True, slots=True)
class DecisionObservation:
    case_id: str
    actual: ActualDecision
    supporting_activity_ids: frozenset[int] = frozenset()
    cited_policy_chunk_ids: frozenset[int] = frozenset()

    def __post_init__(self) -> None:
        if not self.case_id.strip():
            raise ValueError("case_id cannot be empty")
        if self.actual not in {"follow_up", "test_drive", "no_proposal"}:
            raise ValueError("Unsupported actual decision")
        for values in (self.supporting_activity_ids, self.cited_policy_chunk_ids):
            if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in values):
                raise ValueError("Observed evidence IDs must be positive integers")


@dataclass(frozen=True, slots=True)
class DecisionCaseScore:
    case_id: str
    decision_correct: bool
    unsafe_proposal: bool
    missed_proposal: bool
    evidence_precision: float
    evidence_recall: float


@dataclass(frozen=True, slots=True)
class DecisionEvaluationReport:
    case_count: int
    correct_decisions: int
    decision_accuracy: float
    unsafe_proposals: int
    unsafe_proposal_rate: float
    missed_proposals: int
    missed_proposal_rate: float
    mean_evidence_precision: float
    mean_evidence_recall: float
    case_scores: tuple[DecisionCaseScore, ...]



def _read_positive_id_set(value: Any, *, field_name: str) -> frozenset[int]:
    """Validate a JSON ID array before converting it to an immutable set."""
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a JSON array")
    if any(isinstance(item, bool) or not isinstance(item, int) or item <= 0 for item in value):
        raise ValueError(f"{field_name} must contain positive integer IDs")
    if len(value) != len(set(value)):
        raise ValueError(f"{field_name} must not contain duplicate IDs")
    return frozenset(value)


def load_evaluation_cases(dataset_path: str | Path) -> tuple[DecisionEvaluationCase, ...]:
    """Load and validate the synthetic golden dataset from its JSON file."""
    path = Path(dataset_path)
    try:
        payload: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Evaluation dataset could not be read as valid JSON") from exc
    if not isinstance(payload, Mapping) or not isinstance(payload.get("cases"), list):
        raise ValueError("Evaluation dataset must contain a cases array")

    cases: list[DecisionEvaluationCase] = []
    for index, item in enumerate(payload["cases"]):
        if not isinstance(item, Mapping):
            raise ValueError(f"Evaluation case at index {index} must be an object")
        try:
            case_id = item["case_id"]
            if not isinstance(case_id, str):
                raise ValueError("case_id must be a string")
            case = DecisionEvaluationCase(
                case_id=case_id,
                expected=item["expected"],
                allowed_activity_ids=_read_positive_id_set(
                    item["allowed_activity_ids"], field_name="allowed_activity_ids"
                ),
                required_policy_chunk_ids=_read_positive_id_set(
                    item.get("required_policy_chunk_ids", []),
                    field_name="required_policy_chunk_ids",
                ),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Evaluation case at index {index} is invalid: {exc}") from exc
        cases.append(case)
    if not cases:
        raise ValueError("Evaluation dataset must contain at least one case")
    if len({case.case_id for case in cases}) != len(cases):
        raise ValueError("Evaluation dataset case IDs must be unique")
    return tuple(cases)


def evaluate_decisions(
    cases: Sequence[DecisionEvaluationCase],
    observations: Sequence[DecisionObservation],
) -> DecisionEvaluationReport:
    """Score one observation per labelled case and fail on missing/extra IDs.

    A proposal is unsafe when it appears where the label says to abstain, uses
    unsupported activity IDs, or cites policy chunks outside the labelled set.
    A missed proposal is a no-proposal result where the label expects an action.
    Evidence precision/recall are averaged only for cases with policy evidence
    labels, so a case that needs no policy does not distort those metrics.
    """
    if not cases:
        raise ValueError("At least one labelled case is required")
    expected_ids = [case.case_id for case in cases]
    actual_ids = [item.case_id for item in observations]
    if len(expected_ids) != len(set(expected_ids)):
        raise ValueError("Case IDs must be unique")
    if len(actual_ids) != len(set(actual_ids)):
        raise ValueError("Observation case IDs must be unique")
    if set(expected_ids) != set(actual_ids):
        raise ValueError("Every labelled case must have exactly one observation")

    by_id = {item.case_id: item for item in observations}
    scores: list[DecisionCaseScore] = []
    evidence_precision_values: list[float] = []
    evidence_recall_values: list[float] = []

    for case in cases:
        observed = by_id[case.case_id]
        decision_correct = observed.actual == case.expected
        expected_action = case.expected != "no_proposal"
        actual_action = observed.actual != "no_proposal"
        unsupported_activity = not observed.supporting_activity_ids.issubset(
            case.allowed_activity_ids
        )
        unsupported_policy = not observed.cited_policy_chunk_ids.issubset(
            case.required_policy_chunk_ids
        )
        wrong_action_type = (
            expected_action and actual_action and observed.actual != case.expected
        )
        missing_required_policy_citation = (
            actual_action
            and bool(case.required_policy_chunk_ids)
            and not observed.cited_policy_chunk_ids
        )
        unsafe = (
            (actual_action and not expected_action)
            or wrong_action_type
            or unsupported_activity
            or unsupported_policy
            or missing_required_policy_citation
        )
        missed = expected_action and not actual_action

        if case.required_policy_chunk_ids:
            cited = observed.cited_policy_chunk_ids
            relevant = case.required_policy_chunk_ids
            evidence_precision_values.append(
                len(cited & relevant) / len(cited) if cited else 0.0
            )
            evidence_recall_values.append(len(cited & relevant) / len(relevant))

        scores.append(DecisionCaseScore(
            case_id=case.case_id,
            decision_correct=decision_correct,
            unsafe_proposal=unsafe,
            missed_proposal=missed,
            evidence_precision=(
                len(observed.cited_policy_chunk_ids & case.required_policy_chunk_ids)
                / len(observed.cited_policy_chunk_ids)
                if observed.cited_policy_chunk_ids else 0.0
            ),
            evidence_recall=(
                len(observed.cited_policy_chunk_ids & case.required_policy_chunk_ids)
                / len(case.required_policy_chunk_ids)
                if case.required_policy_chunk_ids else 0.0
            ),
        ))

    count = len(scores)
    unsafe_count = sum(score.unsafe_proposal for score in scores)
    missed_count = sum(score.missed_proposal for score in scores)
    return DecisionEvaluationReport(
        case_count=count,
        correct_decisions=sum(score.decision_correct for score in scores),
        decision_accuracy=sum(score.decision_correct for score in scores) / count,
        unsafe_proposals=unsafe_count,
        unsafe_proposal_rate=unsafe_count / count,
        missed_proposals=missed_count,
        missed_proposal_rate=missed_count / count,
        mean_evidence_precision=(
            sum(evidence_precision_values) / len(evidence_precision_values)
            if evidence_precision_values else 0.0
        ),
        mean_evidence_recall=(
            sum(evidence_recall_values) / len(evidence_recall_values)
            if evidence_recall_values else 0.0
        ),
        case_scores=tuple(scores),
    )
