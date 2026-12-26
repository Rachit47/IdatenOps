"""Trusted, read-only business facts used to validate proposal drafts.

The application layer implements ProposalContextProvider. The agent layer does
not run SQL and never treats model output as a source of business facts.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, Sequence
from idatenops.agent.models import LeadIntent

@dataclass(frozen=True, slots=True)
class TrustedProposalFacts:
    lead_id: int
    recorded_activity_ids: tuple[int, ...]
    supporting_activity_ids: tuple[int, ...]
    latest_intent: LeadIntent
    contact_permission: str
    eligible_assignee_ids: tuple[int, ...] = ()
    eligible_listing_ids: tuple[int, ...] = ()
    eligible_salesperson_ids: tuple[int, ...] = ()
    available_slot_ids: tuple[int, ...] = ()
    eligible_booking_combinations: tuple[tuple[int, int, int], ...] = ()
    open_follow_up_task_ids: tuple[int, ...] = ()
    policy_evidence_required: bool = False
    as_of_utc: datetime | None = None
    verified_policy_chunk_ids: tuple[int, ...] = ()
    test_drive_intent_activity_id: int | None = None

    def __post_init__(self) -> None:
        if isinstance(self.lead_id, bool) or self.lead_id <= 0:
            raise ValueError("lead_id must be a positive integer")
        groups = (
            self.recorded_activity_ids, self.supporting_activity_ids,
            self.eligible_assignee_ids, self.eligible_listing_ids,
            self.eligible_salesperson_ids, self.available_slot_ids,
            self.open_follow_up_task_ids, self.verified_policy_chunk_ids,
        )
        for values in groups:
            if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in values):
                raise ValueError("All trusted IDs must be positive integers")
            if len(values) != len(set(values)):
                raise ValueError("Trusted ID collections must not contain duplicates")
        if len(self.eligible_booking_combinations) != len(set(self.eligible_booking_combinations)):
            raise ValueError("Booking combinations must not contain duplicates")
        for combination in self.eligible_booking_combinations:
            if len(combination) != 3 or any(
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
                for value in combination
            ):
                raise ValueError("Booking combinations must contain three positive integer IDs")
            listing_id, salesperson_id, slot_id = combination
            if listing_id not in self.eligible_listing_ids:
                raise ValueError("Booking combination listing must be eligible")
            if salesperson_id not in self.eligible_salesperson_ids:
                raise ValueError("Booking combination salesperson must be eligible")
            if slot_id not in self.available_slot_ids:
                raise ValueError("Booking combination slot must be available")
        if not set(self.supporting_activity_ids).issubset(self.recorded_activity_ids):
            raise ValueError("Supporting activities must belong to recorded lead history")
        if self.contact_permission not in {"permitted", "unknown", "do_not_contact", "not_permitted", "denied"}:
            raise ValueError("Unsupported contact permission value")
        if self.as_of_utc is not None and (self.as_of_utc.tzinfo is None or self.as_of_utc.utcoffset() is None):
            raise ValueError("as_of_utc must be timezone-aware")
        if self.test_drive_intent_activity_id is not None:
            if isinstance(self.test_drive_intent_activity_id, bool) or self.test_drive_intent_activity_id <= 0:
                raise ValueError("test_drive_intent_activity_id must be positive")
            if self.test_drive_intent_activity_id not in self.supporting_activity_ids:
                raise ValueError("Test-drive intent activity must be a supporting activity")

class ProposalContextProvider(Protocol):
    def load_for_lead(
        self,
        *,
        lead_id: int,
        supporting_activity_ids: Sequence[int],
        intent: LeadIntent | None = None,
    ) -> TrustedProposalFacts:
        """Return current, backend-verified business facts for one lead."""
        ...
