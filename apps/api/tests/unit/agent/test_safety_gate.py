from datetime import date

from idatenops.agent.policy_evidence import (
    EvidenceStatus, PolicyQuestion, PolicyEvidenceNode, SavitarPolicyState,
)
from idatenops.agent.safety_gate import (
    RecommendationDecision, check_policy_recommendation, require_human_approval,
)
from idatenops.knowledge.retrieval import PolicyCitation, RetrievedEvidence


class FakeRetriever:
    def __init__(self, evidence=(), error=None):
        self.evidence = evidence
        self.error = error

    def retrieve(self, query, *, as_of, top_k=5, overfetch_factor=4):
        if self.error:
            raise self.error
        from types import SimpleNamespace
        return SimpleNamespace(evidence=self.evidence, no_evidence_reason=None,
                               candidate_count=len(self.evidence), verified_count=len(self.evidence))


def evidence(chunk_id=7):
    return RetrievedEvidence(
        citation=PolicyCitation("SOP-01", "Test Drive SOP", "v1", "Cancellation", chunk_id),
        chunk_text="Staff must confirm the cancellation.", cosine_distance=0.12,
    )


def state_with(evidence_items=()):
    state = SavitarPolicyState(policy_question=PolicyQuestion("cancel test drive", date(2026, 11, 1)))
    return PolicyEvidenceNode(FakeRetriever(evidence_items)).run(state)


def test_allows_draft_with_current_run_citation():
    state = state_with((evidence(),))
    result = check_policy_recommendation(state, [7])
    assert result.decision is RecommendationDecision.ALLOW_DRAFT
    assert result.allowed_citation_chunk_ids == (7,)


def test_blocks_missing_evidence():
    state = state_with()
    result = check_policy_recommendation(state, [7])
    assert result.decision is RecommendationDecision.BLOCK_NO_EVIDENCE


def test_blocks_retrieval_failure():
    state = SavitarPolicyState(policy_question=PolicyQuestion("question", date(2026, 11, 1)))
    state = PolicyEvidenceNode(FakeRetriever(error=TimeoutError())).run(state)
    result = check_policy_recommendation(state, [7])
    assert result.decision is RecommendationDecision.BLOCK_RETRIEVAL_FAILED


def test_blocks_citation_not_in_current_evidence():
    state = state_with((evidence(7),))
    result = check_policy_recommendation(state, [999])
    assert result.decision is RecommendationDecision.BLOCK_INVALID_CITATION


def test_blocks_empty_citations_even_when_evidence_exists():
    state = state_with((evidence(7),))
    result = check_policy_recommendation(state, [])
    assert result.decision is RecommendationDecision.BLOCK_INVALID_CITATION


def test_human_approval_is_separate_from_recommendation():
    assert require_human_approval(False) is False
    assert require_human_approval(True) is True
