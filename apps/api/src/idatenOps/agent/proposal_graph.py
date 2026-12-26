"""Safe LangGraph-compatible proposal node with injected application services.

The node fetches raw activity text at call time. It persists a validated draft
through an injected repository boundary, then returns only its ID and status.
No raw notes, policy text, prompt, or draft body enters checkpoint state.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import NotRequired, Protocol, TypedDict
from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_context import ProposalContextProvider
from idatenops.agent.proposal_pipeline import prepare_proposal
from idatenops.agent.proposal_models import ActionProposalDraft
from idatenops.infrastructure.llm_provider import LLMProvider
from idatenops.knowledge.retrieval import PolicyRetriever

class ActivitySummaryLoader(Protocol):
    def load_summary(self, *, lead_id: int, activity_ids: tuple[int, ...]) -> str:
        """Load bounded activity text from the authoritative activity source."""
        ...

class PolicyQuestionBuilder(Protocol):
    def __call__(self, *, lead_id: int, intent: LeadIntent,
                 activity_ids: tuple[int, ...]) -> tuple[str, date]:
        """Build a focused policy query and its effective local date."""
        ...

class ProposalDraftStore(Protocol):
    def save_draft(self, *, agent_run_id: int, lead_id: int, run_uuid: str,
                   draft: ActionProposalDraft,
                   verified_policy_chunk_ids: tuple[int, ...]) -> int:
        """Persist a pending draft and return its action_proposals primary key.

        The implementation must map to the approved SQL schema. It must not
        approve or execute the action. No concrete SQL adapter is supplied yet.
        """
        ...

class ProposalGraphState(TypedDict):
    lead_id: int
    run_uuid: str
    intent: str
    supporting_activity_ids: list[int]
    agent_run_id: int
    proposal_status: NotRequired[str]
    proposal_reason_code: NotRequired[str]
    policy_chunk_ids: NotRequired[list[int]]
    action_proposal_id: NotRequired[int]

@dataclass(frozen=True, slots=True)
class ProposalGraphDependencies:
    context_provider: ProposalContextProvider
    activity_summary_loader: ActivitySummaryLoader
    llm_provider: LLMProvider
    proposal_store: ProposalDraftStore | None = None
    policy_retriever: PolicyRetriever | None = None
    policy_question_builder: PolicyQuestionBuilder | None = None

def build_proposal_graph_node(dependencies: ProposalGraphDependencies):
    """Build a node callable suitable for ``StateGraph.add_node``."""
    def prepare_proposal_node(state: ProposalGraphState) -> dict[str, object]:
        lead_id = state.get("lead_id")
        run_uuid = state.get("run_uuid")
        activity_ids = tuple(state.get("supporting_activity_ids", ()))
        try:
            intent = LeadIntent(state.get("intent"))
        except (ValueError, TypeError):
            return {"proposal_status": "blocked", "proposal_reason_code": "invalid_intent"}
        if isinstance(lead_id, bool) or not isinstance(lead_id, int) or lead_id <= 0:
            return {"proposal_status": "blocked", "proposal_reason_code": "invalid_lead_id"}
        if not isinstance(run_uuid, str) or not run_uuid.strip():
            return {"proposal_status": "blocked", "proposal_reason_code": "invalid_run_uuid"}
        agent_run_id = state.get("agent_run_id")
        if isinstance(agent_run_id, bool) or not isinstance(agent_run_id, int) or agent_run_id <= 0:
            return {"proposal_status": "blocked", "proposal_reason_code": "invalid_agent_run_id"}
        if not activity_ids or any(isinstance(i, bool) or not isinstance(i, int) or i <= 0 for i in activity_ids):
            return {"proposal_status": "blocked", "proposal_reason_code": "supporting_activity_missing"}
        try:
            summary = dependencies.activity_summary_loader.load_summary(
                lead_id=lead_id, activity_ids=activity_ids
            )
        except Exception:
            return {"proposal_status": "blocked", "proposal_reason_code": "activity_summary_unavailable"}
        if not isinstance(summary, str) or not summary.strip():
            return {"proposal_status": "blocked", "proposal_reason_code": "activity_summary_empty"}

        policy_question = None
        as_of = datetime.now(timezone.utc).date()
        if dependencies.policy_question_builder is not None:
            try:
                policy_question, as_of = dependencies.policy_question_builder(
                    lead_id=lead_id, intent=intent, activity_ids=activity_ids
                )
            except Exception:
                return {"proposal_status": "blocked", "proposal_reason_code": "policy_question_build_failed"}

        result = prepare_proposal(
            lead_id=lead_id, intent=intent,
            supporting_activity_ids=activity_ids,
            activity_summary=summary,
            as_of=as_of,
            context_provider=dependencies.context_provider,
            llm_provider=dependencies.llm_provider,
            policy_retriever=dependencies.policy_retriever,
            policy_question=policy_question,
        )
        safe_update: dict[str, object] = {
            "proposal_status": result.status,
            "proposal_reason_code": result.reason_code,
            "policy_chunk_ids": list(result.verified_policy_chunk_ids),
            "policy_evidence_status": result.evidence_status.value,
        }
        if result.draft is None:
            return safe_update
        if dependencies.proposal_store is None:
            return {
                **safe_update,
                "proposal_status": "blocked",
                "proposal_reason_code": "proposal_persistence_not_configured",
            }
        try:
            proposal_id = dependencies.proposal_store.save_draft(
                agent_run_id=agent_run_id,
                lead_id=lead_id,
                run_uuid=run_uuid,
                draft=result.draft,
                verified_policy_chunk_ids=result.verified_policy_chunk_ids,
            )
        except Exception:
            return {
                **safe_update,
                "proposal_status": "blocked",
                "proposal_reason_code": "proposal_persistence_failed",
            }
        if isinstance(proposal_id, bool) or not isinstance(proposal_id, int) or proposal_id <= 0:
            return {
                **safe_update,
                "proposal_status": "blocked",
                "proposal_reason_code": "invalid_persisted_proposal_id",
            }
        return {**safe_update, "proposal_status": "draft_ready", "action_proposal_id": proposal_id}

    return prepare_proposal_node
