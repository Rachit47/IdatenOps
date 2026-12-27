from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import pytest
from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_models import ActionProposalDraft
from idatenops.agent.proposal_repository import (
    MySQLProposalDraftStore, ProposalIdempotencyConflict,
)

class FakeResult:
    def __init__(self, row=None, lastrowid=None):
        self.row = row
        self.lastrowid = lastrowid
    def mappings(self): return self
    def first(self): return self.row

class FakeSession:
    def __init__(self, run_uuid):
        self.run_uuid = run_uuid
        self.inserted_values = None
        self.next_id = 700
    def begin(self): return nullcontext()
    def execute(self, statement, params):
        sql = str(statement)
        if "SELECT run_uuid" in sql and "FROM agent_runs" in sql:
            return FakeResult({"run_uuid": self.run_uuid, "tenant_id": 1})
        if "SELECT tenant_id FROM sales_leads" in sql:
            return FakeResult((1,))
        if "SELECT action_proposal_id" in sql:
            if self.inserted_values is None:
                return FakeResult(None)
            row = dict(self.inserted_values)
            row["action_proposal_id"] = self.next_id
            return FakeResult(row)
        if "INSERT INTO action_proposals" in sql:
            self.inserted_values = dict(params)
            return SimpleNamespace(lastrowid=self.next_id)
        raise AssertionError(f"Unexpected SQL: {sql}")

def draft_booking():
    return ActionProposalDraft(
        action_type="book_test_drive",
        rationale="Buyer asked for a test drive.",
        supporting_activity_ids=[101],
        test_drive_intent_activity_id=101,
        policy_chunk_ids=[501],
        listing_id=20,
        salesperson_id=30,
        slot_id=40,
    )

def test_mysql_store_maps_test_drive_to_existing_schema_without_message():
    run_uuid = "00000000-0000-4000-8000-000000000123"
    session = FakeSession(run_uuid)
    @contextmanager
    def scope(): yield session
    expiry = datetime.now(timezone.utc) + timedelta(days=1)
    store = MySQLProposalDraftStore(scope, expires_at_provider=lambda: expiry)
    proposal_id = store.save_draft(
        agent_run_id=77, lead_id=7, run_uuid=run_uuid,
        draft=draft_booking(), verified_policy_chunk_ids=(501,),
    )
    assert proposal_id == 700
    values = session.inserted_values
    assert values["agent_run_id"] == 77
    assert values["lead_id"] == 7
    assert values["action_type"] == "book_test_drive"
    assert values["proposal_status"] == "pending"
    assert values["test_drive_intent_activity_id"] == 101
    assert values["proposed_listing_id"] == 20
    assert values["proposed_salesperson_team_member_id"] == 30
    assert values["proposed_test_drive_slot_id"] == 40
    assert values["draft_message"] is None
    assert values["decision_at"] if "decision_at" in values else True

def test_mysql_store_returns_same_id_for_same_idempotent_retry():
    run_uuid = "00000000-0000-4000-8000-000000000123"
    session = FakeSession(run_uuid)
    @contextmanager
    def scope(): yield session
    store = MySQLProposalDraftStore(
        scope, expires_at_provider=lambda: datetime.now(timezone.utc) + timedelta(days=1)
    )
    first = store.save_draft(agent_run_id=77, lead_id=7, run_uuid=run_uuid,
                             draft=draft_booking(), verified_policy_chunk_ids=(501,))
    second = store.save_draft(agent_run_id=77, lead_id=7, run_uuid=run_uuid,
                              draft=draft_booking(), verified_policy_chunk_ids=(501,))
    assert first == second == 700

def test_mysql_store_rejects_changed_payload_under_same_run_key():
    run_uuid = "00000000-0000-4000-8000-000000000123"
    session = FakeSession(run_uuid)
    @contextmanager
    def scope(): yield session
    store = MySQLProposalDraftStore(
        scope, expires_at_provider=lambda: datetime.now(timezone.utc) + timedelta(days=1)
    )
    store.save_draft(agent_run_id=77, lead_id=7, run_uuid=run_uuid,
                     draft=draft_booking(), verified_policy_chunk_ids=(501,))
    changed = draft_booking().model_copy(update={"rationale": "Different rationale"})
    with pytest.raises(ProposalIdempotencyConflict):
        store.save_draft(agent_run_id=77, lead_id=7, run_uuid=run_uuid,
                         draft=changed, verified_policy_chunk_ids=(501,))

def test_mysql_store_requires_uuid_and_future_expiry():
    store = MySQLProposalDraftStore(
        expires_at_provider=lambda: datetime.now(timezone.utc) - timedelta(seconds=1)
    )
    with pytest.raises(ValueError):
        store.save_draft(agent_run_id=77, lead_id=7, run_uuid="not-a-uuid",
                         draft=draft_booking(), verified_policy_chunk_ids=(501,))


def test_mysql_store_rejects_expiry_that_is_not_in_future():
    run_uuid = "00000000-0000-4000-8000-000000000123"
    session = FakeSession(run_uuid)
    @contextmanager
    def scope(): yield session
    store = MySQLProposalDraftStore(
        scope, expires_at_provider=lambda: datetime.now(timezone.utc) - timedelta(seconds=1)
    )
    with pytest.raises(ValueError):
        store.save_draft(agent_run_id=77, lead_id=7, run_uuid=run_uuid,
                         draft=draft_booking(), verified_policy_chunk_ids=(501,))
