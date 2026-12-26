from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest

from sqlalchemy.exc import SQLAlchemyError

from idatenops.actions.approval_service import (
    ActionExecutionError,
    DatabaseOperationFailed,
    InvalidDecision,
    ProposalApprovalService,
    ProposalNotFound,
)


class Result:
    def __init__(self, *, row=None, rows=None, scalar=None):
        self.row = row
        self.rows = rows or []
        self.scalar = scalar

    def mappings(self):
        return self

    def first(self):
        return self.row

    def all(self):
        return self.rows

    def scalars(self):
        return self

    def scalar_one(self):
        return self.scalar


class FakeSession:
    def __init__(self, proposal, *, fail_on=None):
        self.proposal = proposal
        self.calls = []
        self.committed = False
        self.fail_on = fail_on

    @contextmanager
    def begin(self):
        yield self
        self.committed = True

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append((sql, params or {}))
        if self.fail_on and self.fail_on in sql:
            raise SQLAlchemyError("simulated database write failure")
        if "SELECT agent_run_id FROM action_proposals" in sql:
            return Result(row=(self.proposal["agent_run_id"],) if self.proposal else None)
        if "FROM action_proposals" in sql and "SELECT *" in sql:
            return Result(row=self.proposal)
        if "SELECT agent_run_id FROM agent_runs" in sql:
            return Result(row=(self.proposal["agent_run_id"],))
        if "SELECT follow_up_task_id" in sql:
            return Result(row=(44,))
        if "MAX(event_sequence)" in sql:
            return Result(scalar=4)
        if "FROM policy_chunks" in sql:
            return Result(rows=[item["policy_chunk_id"] for item in self.proposal["policy_citations"]])
        return Result()


def proposal_row(**updates):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    row = {
        "action_proposal_id": 17,
        "proposal_uuid": "9d8f0b20-8f0a-4c83-8fb7-09e2db4a24f3",
        "agent_run_id": 3,
        "lead_id": 9,
        "action_type": "create_follow_up_task",
        "proposal_status": "pending",
        "expires_at": now + timedelta(hours=1),
        "policy_citations": None,
    }
    row.update(updates)
    return row


def service_for(session):
    @contextmanager
    def scope():
        yield session

    return ProposalApprovalService(
        scope,
        clock=lambda: datetime.now(timezone.utc),
    )


def test_reject_updates_decision_audit_and_trace_in_one_transaction():
    session = FakeSession(proposal_row())
    result = service_for(session).decide(
        proposal_id=17,
        decision="reject",
        actor_label="local_operator",
        decision_note="Not suitable now",
    )
    assert result.proposal_status == "rejected"
    assert session.committed is True
    sql = "\n".join(call[0] for call in session.calls)
    assert "UPDATE action_proposals" in sql
    assert "INSERT INTO audit_logs" in sql
    assert "INSERT INTO agent_run_events" in sql


def test_approval_marks_proposal_stale_when_policy_evidence_is_missing():
    session = FakeSession(proposal_row())
    result = service_for(session).decide(
        proposal_id=17,
        decision="approve",
        actor_label="local_operator",
    )
    assert result.proposal_status == "stale"
    assert result.reason_code == "policy_evidence_unavailable"
    assert session.committed is True
    assert not any("INSERT INTO follow_up_tasks" in call[0] for call in session.calls)


def test_invalid_decision_is_rejected_before_opening_database():
    service = ProposalApprovalService(session_scope_factory=lambda: pytest.fail("DB must not open"))
    with pytest.raises(InvalidDecision):
        service.decide(proposal_id=1, decision="maybe", actor_label="operator")


def test_invalid_proposal_id_is_rejected():
    service = ProposalApprovalService(session_scope_factory=lambda: pytest.fail("DB must not open"))
    with pytest.raises(ValueError):
        service.decide(proposal_id=True, decision="approve", actor_label="operator")


def test_unknown_proposal_is_reported():
    session = FakeSession(None)
    with pytest.raises(ProposalNotFound):
        service_for(session).decide(
            proposal_id=99, decision="reject", actor_label="local_operator"
        )


def test_policy_citations_are_rechecked_against_mysql_rows():
    import json

    class PolicySession:
        def __init__(self, returned_ids):
            self.returned_ids = returned_ids
            self.params = None

        def execute(self, statement, params):
            self.params = params
            return Result(rows=self.returned_ids)

    row = proposal_row(policy_citations=json.dumps([
        {"policy_chunk_id": 21}, {"policy_chunk_id": 22}
    ]))
    session = PolicySession([21, 22])
    assert ProposalApprovalService._policy_evidence_is_current(
        session, row, datetime.now(timezone.utc).date()
    ) is True
    assert session.params["chunk_ids"] == (21, 22)

    stale_session = PolicySession([21])
    assert ProposalApprovalService._policy_evidence_is_current(
        stale_session, row, datetime.now(timezone.utc).date()
    ) is False


def test_malformed_policy_citations_fail_closed():
    row = proposal_row(policy_citations="not-json")
    assert ProposalApprovalService._policy_evidence_is_current(
        object(), row, datetime.now(timezone.utc).date()
    ) is False


def test_already_approved_proposal_returns_existing_task_without_second_write():
    session = FakeSession(proposal_row(proposal_status="approved"))
    result = service_for(session).decide(
        proposal_id=17, decision="approve", actor_label="local_operator"
    )
    assert result.replayed is True
    assert result.business_record_id == 44
    assert not any("INSERT INTO follow_up_tasks" in call[0] for call in session.calls)
    assert not any("INSERT INTO audit_logs" in call[0] for call in session.calls)


def test_audit_write_failure_rolls_back_the_decision_transaction():
    session = FakeSession(proposal_row(), fail_on="INSERT INTO audit_logs")
    with pytest.raises(DatabaseOperationFailed):
        service_for(session).decide(
            proposal_id=17,
            decision="reject",
            actor_label="local_operator",
        )
    assert session.committed is False


def test_run_lock_is_taken_before_proposal_lock():
    session = FakeSession(proposal_row())
    service_for(session).decide(
        proposal_id=17, decision="reject", actor_label="local_operator"
    )
    sql = [call[0] for call in session.calls]
    run_lock_index = next(
        index for index, query in enumerate(sql)
        if "FROM agent_runs" in query and "FOR UPDATE" in query
    )
    proposal_lock_index = next(
        index for index, query in enumerate(sql)
        if "SELECT * FROM action_proposals" in query and "FOR UPDATE" in query
    )
    assert run_lock_index < proposal_lock_index


def test_expired_proposal_uses_expired_status_not_stale():
    session = FakeSession(proposal_row(expires_at=datetime(2020, 1, 1)))
    result = service_for(session).decide(
        proposal_id=17, decision="approve", actor_label="local_operator"
    )
    assert result.proposal_status == "expired"
    assert result.reason_code == "proposal_expired"


def test_approved_agent_booking_delegates_to_the_shared_booking_service():
    class RecordingBookingService:
        def __init__(self):
            self.kwargs = None

        def book_in_transaction(self, session, **kwargs):
            self.kwargs = kwargs
            return object()

    recording = RecordingBookingService()
    service = ProposalApprovalService(
        session_scope_factory=lambda: pytest.fail("This direct unit test must not open a session"),
        booking_service=recording,
    )
    proposal = {
        "action_proposal_id": 17,
        "proposal_uuid": "9d8f0b20-8f0a-4c83-8fb7-09e2db4a24f3",
        "agent_run_id": 3,
        "lead_id": 9,
        "proposed_listing_id": 20,
        "proposed_salesperson_team_member_id": 30,
        "proposed_test_drive_slot_id": 40,
        "test_drive_intent_activity_id": 55,
    }
    reason = service._execute_test_drive(
        object(),
        proposal=proposal,
        lead={"location_id": 1, "contact_permission": "permitted"},
        actor="local_operator",
        note=None,
        now=datetime(2026, 11, 2, 9, 0),
    )
    assert reason is None
    assert recording.kwargs["booking_origin"] == "approved_agent_proposal"
    assert recording.kwargs["source_proposal_id"] == 17
    assert recording.kwargs["idempotency_key"] == "proposal:17"
    assert recording.kwargs["agent_run_id"] == 3
    assert recording.kwargs["intent_activity_id"] == 55


def test_follow_up_with_unknown_permission_is_blocked_before_assignee_lookup():
    service = ProposalApprovalService(
        session_scope_factory=lambda: pytest.fail("No session scope should be opened"),
    )
    session = FakeSession(proposal_row())
    proposal = {
        "proposed_assignee_team_member_id": 22,
        "proposed_due_at": datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1),
        "proposed_task_type": None,
    }
    reason = service._execute_follow_up(
        session,
        proposal=proposal,
        lead={"location_id": 1, "contact_permission": "unknown"},
        actor="local_operator",
        note=None,
        now=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    assert reason == "permission_unknown"
    assert not any("FROM team_members" in sql for sql, _ in session.calls)
    assert not any("INSERT INTO follow_up_tasks" in sql for sql, _ in session.calls)


def test_permission_review_task_uses_safe_fixed_instructions():
    class FollowUpSession:
        def __init__(self):
            self.calls = []

        def execute(self, statement, params=None):
            sql = str(statement)
            self.calls.append((sql, params or {}))
            return Result(row=(22,))

    service = ProposalApprovalService(
        session_scope_factory=lambda: pytest.fail("No session scope should be opened"),
        code_factory=lambda prefix: f"{prefix}-FIXED",
    )
    session = FollowUpSession()
    reason = service._execute_follow_up(
        session,
        proposal={
            "proposed_assignee_team_member_id": 22,
            "proposed_due_at": datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1),
            "proposed_task_type": "review_contact_permission",
            "action_proposal_id": 17,
            "lead_id": 9,
            "suggested_channel": "phone",
            "title": "Call the buyer now",
            "task_instructions": "Call the buyer and ask for permission.",
            "priority": "normal",
        },
        lead={"location_id": 1, "contact_permission": "unknown"},
        actor="local_operator",
        note=None,
        now=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    assert reason is None
    insert_params = next(params for sql, params in session.calls if "INSERT INTO follow_up_tasks" in sql)
    assert insert_params["title"] == "Review contact permission"
    assert insert_params["instructions"] == "Review and record the buyer's contact permission. Do not contact the buyer."
    assert insert_params["channel"] == "unknown"
