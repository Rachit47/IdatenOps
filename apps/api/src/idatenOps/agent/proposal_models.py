"""Strict model output schema for Savitar's proposed actions."""
from __future__ import annotations
from typing import Annotated, Literal
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, model_validator

PositiveId = Annotated[int, Field(strict=True, gt=0)]
ActionType = Literal["create_follow_up_task", "book_test_drive"]

class ActionProposalDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    action_type: ActionType
    rationale: str = Field(min_length=1, max_length=500)
    supporting_activity_ids: list[PositiveId] = Field(min_length=1, max_length=20)
    policy_chunk_ids: list[PositiveId] = Field(default_factory=list, max_length=20)
    assignee_id: PositiveId | None = None
    task_title: str | None = Field(default=None, min_length=1, max_length=120)
    task_description: str | None = Field(default=None, max_length=1000)
    task_due_at_utc: str | None = Field(default=None, max_length=40)
    listing_id: PositiveId | None = None
    salesperson_id: PositiveId | None = None
    slot_id: PositiveId | None = None
    test_drive_intent_activity_id: PositiveId | None = None

    @model_validator(mode="after")
    def validate_action_fields(self):
        if self.action_type == "create_follow_up_task":
            if self.assignee_id is None or self.task_title is None or self.task_due_at_utc is None:
                raise ValueError("Follow-up drafts require assignee, title, and due time")
            try:
                due_at = datetime.fromisoformat(self.task_due_at_utc.replace("Z", "+00:00"))
            except ValueError:
                raise ValueError("task_due_at_utc must be a valid ISO-8601 timestamp") from None
            if due_at.tzinfo is None or due_at.utcoffset() is None:
                raise ValueError("task_due_at_utc must include a timezone")
            if any(value is not None for value in (self.listing_id, self.salesperson_id, self.slot_id)):
                raise ValueError("Follow-up drafts cannot contain test-drive fields")
        else:
            if any(value is None for value in (self.listing_id, self.salesperson_id, self.slot_id)):
                raise ValueError("Test-drive drafts require listing, salesperson, and slot IDs")
            if any(value is not None for value in (self.assignee_id, self.task_title, self.task_due_at_utc)):
                raise ValueError("Test-drive drafts cannot contain follow-up task fields")
            if self.test_drive_intent_activity_id is None:
                raise ValueError("Test-drive drafts require the recorded intent activity ID")
            if self.test_drive_intent_activity_id not in self.supporting_activity_ids:
                raise ValueError("The test-drive intent activity must be a supporting activity")
        if self.action_type == "create_follow_up_task" and self.test_drive_intent_activity_id is not None:
            raise ValueError("Follow-up drafts cannot contain a test-drive intent activity ID")
        if len(self.supporting_activity_ids) != len(set(self.supporting_activity_ids)):
            raise ValueError("Supporting activity IDs must be unique")
        if len(self.policy_chunk_ids) != len(set(self.policy_chunk_ids)):
            raise ValueError("Policy chunk IDs must be unique")
        return self

class ProposalDraftEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    proposal: ActionProposalDraft | None
