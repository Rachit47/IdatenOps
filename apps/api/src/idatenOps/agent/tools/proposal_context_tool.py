"""Read-only tool for fetching backend-verified proposal facts."""
from __future__ import annotations

from contextlib import nullcontext
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from idatenops.agent.models import LeadIntent
from idatenops.leads.proposal_context_provider import MySQLProposalContextProvider


class ProposalContextInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    lead_id: int = Field(gt=0)
    supporting_activity_ids: list[int] = Field(min_length=1, max_length=20)
    intent: Literal["test_drive", "follow_up", "human_review"]
    tenant_id: int | None = Field(default=None, gt=0)


def get_proposal_context_tool(session: Session, request: ProposalContextInput) -> dict:
    """Read trusted facts without changing business records."""
    provider = MySQLProposalContextProvider(lambda: nullcontext(session))
    load_kwargs = {
        "lead_id": request.lead_id,
        "supporting_activity_ids": request.supporting_activity_ids,
        "intent": LeadIntent(request.intent),
    }
    if request.tenant_id is not None:
        load_kwargs["tenant_id"] = request.tenant_id
    facts = provider.load_for_lead(**load_kwargs)
    return {
        "lead_id": facts.lead_id,
        "recorded_activity_ids": list(facts.recorded_activity_ids),
        "supporting_activity_ids": list(facts.supporting_activity_ids),
        "latest_intent": facts.latest_intent.value,
        "contact_permission": facts.contact_permission,
        "eligible_assignee_ids": list(facts.eligible_assignee_ids),
        "eligible_listing_ids": list(facts.eligible_listing_ids),
        "eligible_salesperson_ids": list(facts.eligible_salesperson_ids),
        "available_slot_ids": list(facts.available_slot_ids),
        "eligible_booking_combinations": [list(item) for item in facts.eligible_booking_combinations],
        "open_follow_up_task_ids": list(facts.open_follow_up_task_ids),
        "policy_evidence_required": facts.policy_evidence_required,
        "test_drive_intent_activity_id": facts.test_drive_intent_activity_id,
        "as_of_utc": facts.as_of_utc.isoformat() if facts.as_of_utc else None,
    }
