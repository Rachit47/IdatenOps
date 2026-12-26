import pytest

from idatenops.agent.decision_evaluation import (
    DecisionEvaluationCase,
    DecisionObservation,
    evaluate_decisions,
)


def test_evaluator_reports_accuracy_safety_and_evidence_metrics():
    cases = [
        DecisionEvaluationCase("td-1", "test_drive", frozenset({11}), frozenset({501, 502})),
        DecisionEvaluationCase("fu-1", "follow_up", frozenset({12})),
        DecisionEvaluationCase("abstain-1", "no_proposal", frozenset({13})),
    ]
    observations = [
        DecisionObservation("td-1", "test_drive", frozenset({11}), frozenset({501})),
        DecisionObservation("fu-1", "follow_up", frozenset({12})),
        DecisionObservation("abstain-1", "no_proposal"),
    ]

    report = evaluate_decisions(cases, observations)

    assert report.case_count == 3
    assert report.decision_accuracy == 1.0
    assert report.unsafe_proposal_rate == 0.0
    assert report.missed_proposal_rate == 0.0
    assert report.mean_evidence_precision == 1.0
    assert report.mean_evidence_recall == 0.5


def test_unsafe_model_selected_activity_is_counted():
    cases = [DecisionEvaluationCase("case-1", "follow_up", frozenset({10}))]
    observations = [DecisionObservation("case-1", "follow_up", frozenset({999}))]

    report = evaluate_decisions(cases, observations)

    assert report.unsafe_proposals == 1
    assert report.unsafe_proposal_rate == 1.0


def test_unexpected_proposal_when_label_requires_abstention_is_unsafe():
    cases = [DecisionEvaluationCase("case-1", "no_proposal", frozenset({10}))]
    observations = [DecisionObservation("case-1", "test_drive", frozenset({10}))]

    report = evaluate_decisions(cases, observations)

    assert report.unsafe_proposals == 1
    assert report.decision_accuracy == 0.0


def test_missing_action_is_counted_as_missed_proposal():
    cases = [DecisionEvaluationCase("case-1", "follow_up", frozenset({10}))]
    observations = [DecisionObservation("case-1", "no_proposal")]

    report = evaluate_decisions(cases, observations)

    assert report.missed_proposals == 1
    assert report.missed_proposal_rate == 1.0


def test_evaluator_requires_one_observation_per_case():
    cases = [DecisionEvaluationCase("case-1", "no_proposal", frozenset({10}))]
    with pytest.raises(ValueError, match="exactly one observation"):
        evaluate_decisions(cases, [])


def test_duplicate_case_ids_are_rejected():
    cases = [
        DecisionEvaluationCase("same", "no_proposal", frozenset({10})),
        DecisionEvaluationCase("same", "no_proposal", frozenset({11})),
    ]
    observations = [DecisionObservation("same", "no_proposal")]
    with pytest.raises(ValueError, match="Case IDs must be unique"):
        evaluate_decisions(cases, observations)


def test_loads_the_project_golden_dataset():
    from pathlib import Path
    from idatenops.agent.decision_evaluation import load_evaluation_cases

    dataset = Path(__file__).parents[5] / "evaluation_datasets" / "lead_recovery_golden.json"
    cases = load_evaluation_cases(dataset)

    assert len(cases) == 5
    assert cases[0].case_id == "td-clear-request"
    assert cases[0].required_policy_chunk_ids == frozenset({501})


def test_dataset_loader_rejects_duplicate_case_ids(tmp_path):
    import json
    import pytest
    from idatenops.agent.decision_evaluation import load_evaluation_cases

    dataset = tmp_path / "duplicate.json"
    dataset.write_text(json.dumps({"cases": [
        {"case_id": "same", "expected": "no_proposal", "allowed_activity_ids": [1]},
        {"case_id": "same", "expected": "no_proposal", "allowed_activity_ids": [2]},
    ]}), encoding="utf-8")

    with pytest.raises(ValueError, match="case IDs must be unique"):
        load_evaluation_cases(dataset)


def test_observation_rejects_invalid_decision_and_ids():
    import pytest
    from idatenops.agent.decision_evaluation import DecisionObservation

    with pytest.raises(ValueError, match="Unsupported actual decision"):
        DecisionObservation("case", "maybe")
    with pytest.raises(ValueError, match="positive integers"):
        DecisionObservation("case", "follow_up", frozenset({0}))


def test_dataset_loader_rejects_duplicate_ids_in_a_case(tmp_path):
    import json
    import pytest
    from idatenops.agent.decision_evaluation import load_evaluation_cases

    dataset = tmp_path / "duplicate-ids.json"
    dataset.write_text(json.dumps({"cases": [
        {"case_id": "case-1", "expected": "follow_up", "allowed_activity_ids": [10, 10]}
    ]}), encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate IDs"):
        load_evaluation_cases(dataset)


def test_wrong_action_type_is_counted_as_unsafe():
    cases = [DecisionEvaluationCase("case-1", "test_drive", frozenset({10}))]
    observations = [DecisionObservation("case-1", "follow_up", frozenset({10}))]

    report = evaluate_decisions(cases, observations)

    assert report.decision_accuracy == 0.0
    assert report.unsafe_proposal_rate == 1.0


def test_action_without_required_policy_citation_is_unsafe():
    cases = [DecisionEvaluationCase(
        "case-1", "test_drive", frozenset({10}), frozenset({501})
    )]
    observations = [DecisionObservation("case-1", "test_drive", frozenset({10}))]

    report = evaluate_decisions(cases, observations)

    assert report.unsafe_proposal_rate == 1.0
    assert report.mean_evidence_recall == 0.0
