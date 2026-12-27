"""Application adapter that builds trusted facts for Agent Savitar proposals."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import ContextManager
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_context import TrustedProposalFacts
from idatenops.leads import proposal_context_repository as repository

SessionScopeFactory = Callable[[], ContextManager[Session]]


class ProposalContextUnavailable(RuntimeError):
    """Raised when the authoritative database cannot verify proposal context."""


class MySQLProposalContextProvider:
    """Load current lead, activity, staff, inventory and slot facts from MySQL.

    This provider is read-only. It does not trust IDs selected by the model and
    does not reserve inventory, staff or slots.
    """

    def __init__(
        self,
        session_scope_factory: SessionScopeFactory,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._session_scope_factory = session_scope_factory
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def load_for_lead(
        self,
        *,
        lead_id: int,
        supporting_activity_ids: Sequence[int],
        intent: LeadIntent | None = None,
        tenant_id: int | None = None,
    ) -> TrustedProposalFacts:
        if isinstance(lead_id, bool) or not isinstance(lead_id, int) or lead_id <= 0:
            raise ValueError("lead_id must be a positive integer")
        if tenant_id is not None and (
            isinstance(tenant_id, bool) or not isinstance(tenant_id, int) or tenant_id <= 0
        ):
            raise ValueError("tenant_id must be a positive integer")
        if intent is not None and not isinstance(intent, LeadIntent):
            raise ValueError("intent must be a LeadIntent or None")
        activity_ids = tuple(supporting_activity_ids)
        if not activity_ids or any(
            isinstance(value, bool) or not isinstance(value, int) or value <= 0
            for value in activity_ids
        ):
            raise ValueError("supporting_activity_ids must contain positive integers")
        if len(activity_ids) != len(set(activity_ids)):
            raise ValueError("supporting_activity_ids must be unique")

        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("clock must return a timezone-aware datetime")
        now_utc = now.astimezone(timezone.utc)
        now_utc_naive = now_utc.replace(tzinfo=None)

        try:
            with self._session_scope_factory() as session:
                lead_row = repository.load_lead_proposal_facts(
                    session, lead_id=lead_id, tenant_id=tenant_id
                )
                if lead_row is None:
                    raise ProposalContextUnavailable("Lead does not exist")
                lead = dict(lead_row)
                resolved_tenant_id = (
                    int(lead["tenant_id"])
                    if lead.get("tenant_id") is not None
                    else tenant_id
                )
                if tenant_id is not None and resolved_tenant_id != tenant_id:
                    raise ProposalContextUnavailable("Lead does not exist")
                lead["tenant_id"] = resolved_tenant_id

                # Fail fast for closed leads before running remaining queries.
                if lead["stage"] in {"won", "lost", "invalid"}:
                    raise ProposalContextUnavailable("Lead is not open for recovery")

                activity_rows = repository.load_recorded_activity_ids(
                    session, lead_id=lead_id, tenant_id=resolved_tenant_id
                )
                recorded_ids = tuple(int(row["lead_activity_id"]) for row in activity_rows)
                selected_rows = repository.load_supporting_activities(
                    session,
                    lead_id=lead_id,
                    activity_ids=activity_ids,
                    tenant_id=resolved_tenant_id,
                )
                if len(selected_rows) != len(activity_ids):
                    raise ProposalContextUnavailable("Supporting activity is not recorded for this lead")
                selected_by_id = {int(row["lead_activity_id"]): row for row in selected_rows}
                if set(selected_by_id) != set(activity_ids):
                    raise ProposalContextUnavailable("Supporting activity set could not be verified")

                if intent is None:
                    typed_test_drive_events = [
                        row for row in activity_rows
                        if row["direction"] == "inbound"
                        and row["activity_type"] in {
                            "test_drive_requested", "test_drive_request_withdrawn"
                        }
                    ]
                    if typed_test_drive_events and typed_test_drive_events[0]["activity_type"] == "test_drive_requested":
                        intent = LeadIntent.TEST_DRIVE
                    else:
                        # Generic or free-text activity must not be guessed into an action.
                        intent = LeadIntent.HUMAN_REVIEW

                test_drive_activity_id = None
                if intent is LeadIntent.TEST_DRIVE:
                    inbound = [
                        row for row in selected_rows
                        if row["direction"] == "inbound"
                    ]
                    if len(inbound) != 1:
                        raise ProposalContextUnavailable(
                            "A test-drive proposal needs one exact supporting inbound activity"
                        )
                    test_drive_activity_id = int(inbound[0]["lead_activity_id"])
                    typed_events = [
                        row for row in activity_rows
                        if row["direction"] == "inbound"
                        and row["activity_type"] in {
                            "test_drive_requested", "test_drive_request_withdrawn"
                        }
                    ]
                    if typed_events:
                        latest_typed = typed_events[0]
                        if latest_typed["activity_type"] != "test_drive_requested":
                            raise ProposalContextUnavailable(
                                "The latest typed test-drive event is not a request"
                            )
                        if int(latest_typed["lead_activity_id"]) != test_drive_activity_id:
                            raise ProposalContextUnavailable(
                                "The test-drive request is no longer the latest typed event"
                            )
                    else:
                        latest_inbound = next(
                            (row for row in activity_rows if row["direction"] == "inbound"),
                            None,
                        )
                        if (
                            latest_inbound is None
                            or int(latest_inbound["lead_activity_id"]) != test_drive_activity_id
                        ):
                            raise ProposalContextUnavailable(
                                "The supporting test-drive activity is not the latest inbound activity"
                            )

                open_task_ids = repository.load_open_follow_up_task_ids(
                    session, lead_id=lead_id, tenant_id=resolved_tenant_id
                )
                assignee_ids = repository.load_eligible_assignee_ids(
                    session,
                    location_id=int(lead["location_id"]),
                    tenant_id=resolved_tenant_id,
                )
                if intent is LeadIntent.TEST_DRIVE:
                    listing_ids = repository.load_eligible_listing_ids(session, lead=lead)
                    salesperson_ids = repository.load_eligible_salesperson_ids(
                        session,
                        location_id=int(lead["location_id"]),
                        tenant_id=resolved_tenant_id,
                    )
                    combinations = repository.load_eligible_booking_combinations(
                        session, lead=lead, now_utc_naive=now_utc_naive
                    )
                else:
                    listing_ids = ()
                    salesperson_ids = ()
                    combinations = ()
        except ProposalContextUnavailable:
            raise
        except Exception as exc:
            raise ProposalContextUnavailable("Trusted proposal facts could not be loaded") from exc

        # A closed lead must not receive a new agent proposal.
        if lead["stage"] in {"won", "lost", "invalid"}:
            raise ProposalContextUnavailable("Lead is not open for recovery")

        # The product requires procedure evidence for each proposed action.
        # Missing or inactive policy evidence is handled as a blocked proposal.
        return TrustedProposalFacts(
            lead_id=lead_id,
            recorded_activity_ids=recorded_ids,
            supporting_activity_ids=activity_ids,
            latest_intent=intent,
            contact_permission=str(lead["contact_permission"]),
            eligible_assignee_ids=assignee_ids,
            eligible_listing_ids=listing_ids,
            eligible_salesperson_ids=salesperson_ids,
            available_slot_ids=tuple(sorted({slot_id for _, _, slot_id in combinations})),
            eligible_booking_combinations=combinations,
            open_follow_up_task_ids=open_task_ids,
            policy_evidence_required=True,
            as_of_utc=now_utc,
            test_drive_intent_activity_id=test_drive_activity_id,
        )
