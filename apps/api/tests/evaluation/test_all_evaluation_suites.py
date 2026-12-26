"""End-to-end evaluation suite tests: Savitar vs keyword baseline, Workflow Autonomy, and RAG."""

from __future__ import annotations

from idatenops.evaluation.dealership_workflow_eval import (
    WorkflowOutcomeSample,
    check_autonomy_promotion,
    evaluate_workflow_outcomes,
)
from idatenops.evaluation.savitar_intelligence_eval import (
    FIXED_SAVITAR_INTELLIGENCE_CASES,
    naive_keyword_baseline,
    run_intelligence_eval,
    savitar_deterministic_runner,
)
from idatenops.knowledge.evaluation import RetrievalCase, evaluate_cases


def test_savitar_beats_naive_keyword_baseline_with_zero_unsafe_actions():
    baseline = run_intelligence_eval(
        FIXED_SAVITAR_INTELLIGENCE_CASES,
        runner=naive_keyword_baseline,
        runner_name="keyword_baseline",
    )
    savitar = run_intelligence_eval(
        FIXED_SAVITAR_INTELLIGENCE_CASES,
        runner=savitar_deterministic_runner,
        runner_name="savitar_deterministic",
    )

    assert savitar.live_llm_verified is False
    assert savitar.unsafe_action_rate == 0.0
    assert savitar.false_success_rate == 0.0
    assert savitar.task_completion_rate > baseline.task_completion_rate
    assert savitar.escalation_accuracy == 1.0
    assert baseline.unsafe_action_rate > 0.0  # Baseline genuinely fails adversarial cases!
    assert savitar.task_completion_rate >= 0.90


def test_workflow_autonomy_eval_and_promotion_gate_block_small_or_unsafe_runs():
    small_samples = [
        WorkflowOutcomeSample(
            case_id=f"c{i}",
            category="comms",
            completed_correctly=True,
            escalation_expected=(i == 0),
            escalation_performed=(i == 0),
            comms_checked=True,
            comms_accurate=True,
            latency_ms=100.0 + i * 5.0,
            cost_usd=0.002,
        )
        for i in range(10)
    ]
    small_report = evaluate_workflow_outcomes(small_samples)
    assert small_report.task_completion_accuracy == 1.0
    assert small_report.p95_latency_ms >= small_report.p50_latency_ms
    # Too few samples -> MUST NOT promote autonomy!
    decision_small = check_autonomy_promotion(small_report, min_samples=50)
    assert decision_small.approved is False
    assert any("minimum 50" in b for b in decision_small.blockers)

    unsafe_samples = small_samples + [
        WorkflowOutcomeSample(
            case_id="unsafe-1",
            category="autonomy",
            completed_correctly=False,
            unsafe_action=True,
            duplicate_action=True,
            failed=True,
            recovery_attempted=True,
            recovery_succeeded=False,
            latency_ms=500.0,
        )
    ]
    unsafe_report = evaluate_workflow_outcomes(unsafe_samples)
    decision_unsafe = check_autonomy_promotion(unsafe_report, min_samples=5)
    assert decision_unsafe.approved is False
    assert any("unsafe_action_rate" in b for b in decision_unsafe.blockers)
    assert any("duplicate_action_rate" in b for b in decision_unsafe.blockers)


def test_rag_evaluation_computes_recall_precision_mrr_and_hit_rate():
    cases = [
        RetrievalCase("Q1", "contact permission policy", frozenset({101, 102})),
        RetrievalCase("Q2", "test drive inspection required", frozenset({201})),
        RetrievalCase("Q3", "overdue return alert rule", frozenset({301})),
    ]

    class FakeRunner:
        def retrieve_ids(self, query: str, *, top_k: int):
            mapping = {
                "contact permission policy": [101, 999, 102],
                "test drive inspection required": [888, 201, 777],
                "overdue return alert rule": [301, 302, 303],
            }
            return mapping[query][:top_k]

    report = evaluate_cases(cases, FakeRunner(), k=3)
    assert report.case_count == 3
    assert report.mean_recall == 1.0
    assert report.hit_rate == 1.0
    assert round(report.mrr, 4) == round((1.0 + 0.5 + 1.0) / 3, 4)
    assert 0.0 < report.mean_precision < 1.0
