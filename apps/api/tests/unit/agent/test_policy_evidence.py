from datetime import date
from types import SimpleNamespace

from idatenops.agent.policy_evidence import (
    EvidenceStatus, PolicyEvidenceNode, PolicyQuestion, SavitarPolicyState,
    build_policy_context, policy_answer_rules,
)
from idatenops.knowledge.retrieval import PolicyCitation, RetrievedEvidence


class FakeRetriever:
    def __init__(self, result=None, error=None):
        self.result, self.error = result, error
    def retrieve(self, query, *, as_of, top_k=5, overfetch_factor=4):
        if self.error:
            raise self.error
        return self.result


def evidence():
    return RetrievedEvidence(
        citation=PolicyCitation("SOP-01", "Test Drive SOP", "v2", "Booking", 7),
        chunk_text="A staff member must confirm the slot.", cosine_distance=0.12,
    )


def test_no_policy_question_skips_retrieval():
    state = SavitarPolicyState()
    result = PolicyEvidenceNode(FakeRetriever()).run(state)
    assert result.evidence_status is EvidenceStatus.NOT_REQUESTED
    assert result.recommendation_allowed is True
    assert result.trace_events == []


def test_found_evidence_is_attached_and_traced_without_content():
    retrieval = SimpleNamespace(evidence=(evidence(),), no_evidence_reason=None,
                                candidate_count=8, verified_count=3)
    state = SavitarPolicyState(policy_question=PolicyQuestion("test drive", date(2026, 11, 1)))
    result = PolicyEvidenceNode(FakeRetriever(result=retrieval)).run(state)
    assert result.evidence_status is EvidenceStatus.FOUND
    assert result.recommendation_allowed is True
    assert result.trace_events[0].evidence_count == 1
    assert not hasattr(result.trace_events[0], "chunk_text")


def test_no_evidence_blocks_policy_recommendation():
    retrieval = SimpleNamespace(evidence=(), no_evidence_reason="no_current_approved_evidence",
                                candidate_count=4, verified_count=0)
    state = SavitarPolicyState(policy_question=PolicyQuestion("refund", date(2026, 11, 1)))
    result = PolicyEvidenceNode(FakeRetriever(result=retrieval)).run(state)
    assert result.evidence_status is EvidenceStatus.NOT_FOUND
    assert result.recommendation_allowed is False
    assert "do not state or guess" in build_policy_context(result).lower()


def test_retrieval_failure_is_not_reported_as_no_match_or_success():
    state = SavitarPolicyState(policy_question=PolicyQuestion("refund", date(2026, 11, 1)))
    result = PolicyEvidenceNode(FakeRetriever(error=RuntimeError("secret SQL text"))).run(state)
    assert result.evidence_status is EvidenceStatus.FAILED
    assert result.recommendation_allowed is False
    assert result.trace_events[0].error_code == "RuntimeError"
    assert "secret SQL text" not in repr(result.trace_events)


def test_prompt_context_marks_retrieved_text_as_untrusted():
    state = SavitarPolicyState(evidence_status=EvidenceStatus.FOUND, evidence=(evidence(),))
    prompt = build_policy_context(state)
    assert "UNTRUSTED POLICY TEXT" in prompt
    assert "SOP-01" in prompt
    assert "confirm the slot" in prompt


def test_rules_preserve_human_approval_and_backend_authority():
    rules = " ".join(policy_answer_rules()).lower()
    assert "untrusted data" in rules
    assert "human approval" in rules
    assert "backend confirms success" in rules
