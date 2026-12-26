"""Deterministic checks for untrusted model-generated proposal drafts."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_context import TrustedProposalFacts
from idatenops.agent.proposal_models import ActionProposalDraft

@dataclass(frozen=True, slots=True)
class ProposalGateResult:
    allowed: bool
    reason_code: str | None = None

def validate_proposal_draft(
    draft: ActionProposalDraft,
    facts: TrustedProposalFacts,
    *,
    verified_policy_chunk_ids: tuple[int, ...] | None = None,
) -> ProposalGateResult:
    """Validate every model-selected ID against current trusted facts."""
    if facts.lead_id <= 0:
        return ProposalGateResult(False, "invalid_lead_id")
    if not set(draft.supporting_activity_ids).issubset(facts.supporting_activity_ids):
        return ProposalGateResult(False, "unsupported_activity_reference")
    verified = (verified_policy_chunk_ids if verified_policy_chunk_ids is not None
                else facts.verified_policy_chunk_ids)
    if facts.policy_evidence_required and not draft.policy_chunk_ids:
        return ProposalGateResult(False, "policy_evidence_not_cited")
    if not set(draft.policy_chunk_ids).issubset(verified):
        return ProposalGateResult(False, "unverified_policy_reference")

    if draft.action_type == "create_follow_up_task":
        if facts.latest_intent == LeadIntent.HUMAN_REVIEW:
            return ProposalGateResult(False, "human_review_required")
        if draft.assignee_id not in facts.eligible_assignee_ids:
            return ProposalGateResult(False, "assignee_not_eligible")
        if facts.as_of_utc is not None:
            due_at = datetime.fromisoformat(draft.task_due_at_utc.replace("Z", "+00:00"))
            if due_at <= facts.as_of_utc:
                return ProposalGateResult(False, "follow_up_due_time_not_future")
        return ProposalGateResult(True)

    if facts.contact_permission != "permitted":
        return ProposalGateResult(False, "contact_permission_not_permitted")
    if facts.latest_intent != LeadIntent.TEST_DRIVE:
        return ProposalGateResult(False, "latest_intent_not_test_drive")
    if facts.test_drive_intent_activity_id is None:
        return ProposalGateResult(False, "test_drive_intent_activity_missing")
    if draft.test_drive_intent_activity_id != facts.test_drive_intent_activity_id:
        return ProposalGateResult(False, "test_drive_intent_activity_mismatch")
    if draft.listing_id not in facts.eligible_listing_ids:
        return ProposalGateResult(False, "listing_not_eligible")
    if draft.salesperson_id not in facts.eligible_salesperson_ids:
        return ProposalGateResult(False, "salesperson_not_eligible")
    if draft.slot_id not in facts.available_slot_ids:
        return ProposalGateResult(False, "slot_not_available")
    if facts.eligible_booking_combinations and (
        draft.listing_id, draft.salesperson_id, draft.slot_id
    ) not in facts.eligible_booking_combinations:
        return ProposalGateResult(False, "booking_combination_not_available")
    return ProposalGateResult(True)
