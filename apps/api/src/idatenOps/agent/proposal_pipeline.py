"""Framework-neutral orchestration for policy evidence and proposal drafting."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from idatenops.agent.models import LeadIntent
from idatenops.agent.policy_evidence import (
    EvidenceStatus, PolicyEvidenceNode, PolicyQuestion, SavitarPolicyState,
    build_policy_context,
)
from idatenops.agent.proposal_context import ProposalContextProvider
from idatenops.agent.proposal_drafting import draft_action_proposal
from idatenops.agent.proposal_gate import ProposalGateResult
from idatenops.agent.proposal_models import ActionProposalDraft
from idatenops.knowledge.retrieval import PolicyRetriever
from idatenops.infrastructure.llm_provider import LLMProvider

@dataclass(frozen=True, slots=True)
class ProposalPipelineResult:
    draft: ActionProposalDraft | None
    gate: ProposalGateResult | None
    evidence_status: EvidenceStatus
    verified_policy_chunk_ids: tuple[int, ...]
    failure_code: str | None = None

    @property
    def proposal(self) -> ActionProposalDraft | None:
        """Compatibility alias used by the graph adapter."""
        return self.draft

    @property
    def status(self) -> str:
        if self.draft is not None and self.gate is not None and self.gate.allowed:
            return "draft_ready"
        if self.failure_code == "model_declined_to_propose":
            return "no_proposal"
        return "blocked" if self.failure_code or self.gate else "no_proposal"

    @property
    def reason_code(self) -> str:
        return self.failure_code or (self.gate.reason_code if self.gate else "model_declined_to_propose")


def prepare_proposal(
    *, lead_id: int,
    intent: LeadIntent | None = None,
    supporting_activity_ids: tuple[int, ...],
    activity_summary: str,
    as_of: date | None = None,
    context_provider: ProposalContextProvider,
    llm_provider: LLMProvider,
    policy_retriever: PolicyRetriever | None = None,
    policy_question: str | None = None,
) -> ProposalPipelineResult:
    """Load trusted facts, verify policy, draft once, and apply the hard gate."""
    empty_status = EvidenceStatus.NOT_REQUESTED
    try:
        facts = context_provider.load_for_lead(
            lead_id=lead_id,
            supporting_activity_ids=supporting_activity_ids,
            intent=intent,
        )
    except Exception:
        return ProposalPipelineResult(None, None, empty_status, (), "trusted_context_unavailable")
    effective_intent = intent or facts.latest_intent
    if facts.lead_id != lead_id or facts.latest_intent != effective_intent or tuple(supporting_activity_ids) != facts.supporting_activity_ids:
        return ProposalPipelineResult(None, None, empty_status, (), "trusted_context_mismatch")
    effective_as_of = as_of or date.today()

    evidence_status = EvidenceStatus.NOT_REQUESTED
    policy_context = "No policy evidence is required for this proposal."
    verified_ids: tuple[int, ...] = ()
    if facts.policy_evidence_required:
        if policy_retriever is None or not policy_question:
            return ProposalPipelineResult(None, None, EvidenceStatus.NOT_FOUND, (), "required_policy_evidence_unavailable")
        policy_state = SavitarPolicyState(policy_question=PolicyQuestion(policy_question, effective_as_of))
        policy_state = PolicyEvidenceNode(policy_retriever).run(policy_state)
        evidence_status = policy_state.evidence_status
        if evidence_status is not EvidenceStatus.FOUND:
            return ProposalPipelineResult(None, None, evidence_status, (), "required_policy_evidence_unavailable")
        verified_ids = tuple(item.citation.policy_chunk_id for item in policy_state.evidence)
        policy_context = build_policy_context(policy_state)

    try:
        draft, gate = draft_action_proposal(
            provider=llm_provider,
            lead_id=lead_id,
            facts=facts,
            activity_summary=activity_summary,
            policy_context=policy_context,
            verified_policy_chunk_ids=verified_ids,
        )
    except Exception:
        return ProposalPipelineResult(None, None, evidence_status, verified_ids, "proposal_drafting_failed")
    if draft is None and gate is None:
        return ProposalPipelineResult(None, None, evidence_status, verified_ids, "model_declined_to_propose")
    if draft is None:
        return ProposalPipelineResult(None, gate, evidence_status, verified_ids,
                                      gate.reason_code if gate else "proposal_blocked")
    return ProposalPipelineResult(draft, gate, evidence_status, verified_ids,
                                  None if gate and gate.allowed else (gate.reason_code if gate else "proposal_blocked"))
