from datetime import datetime, timezone

import pytest

from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_context import TrustedProposalFacts
from idatenops.agent.proposal_models import ActionProposalDraft
from idatenops.agent.proposal_gate import validate_proposal_draft


def facts(**overrides):
    values = dict(
        lead_id=10,
        recorded_activity_ids=(100, 101),
        supporting_activity_ids=(101,),
        test_drive_intent_activity_id=101,
        latest_intent=LeadIntent.TEST_DRIVE,
        contact_permission="permitted",
        eligible_assignee_ids=(7,),
        eligible_listing_ids=(20,),
        eligible_salesperson_ids=(30,),
        available_slot_ids=(40,),
        eligible_booking_combinations=((20, 30, 40),),
        policy_evidence_required=True,
        as_of_utc=datetime.now(timezone.utc),
    )
    values.update(overrides)
    return TrustedProposalFacts(**values)


def booking_draft(**overrides):
    values = dict(
        action_type="book_test_drive",
        rationale="The buyer asked for a test drive.",
        supporting_activity_ids=[101],
        test_drive_intent_activity_id=101,
        policy_chunk_ids=[501],
        listing_id=20,
        salesperson_id=30,
        slot_id=40,
    )
    values.update(overrides)
    return ActionProposalDraft(**values)


def test_trusted_facts_reject_supporting_activity_not_in_history():
    with pytest.raises(ValueError):
        facts(supporting_activity_ids=(999,))


def test_gate_allows_booking_when_every_fact_matches():
    result = validate_proposal_draft(
        booking_draft(), facts(), verified_policy_chunk_ids=(501,)
    )
    assert result.allowed is True
    assert result.reason_code is None


def test_gate_rejects_unverified_policy_chunk():
    result = validate_proposal_draft(
        booking_draft(policy_chunk_ids=[999]), facts(), verified_policy_chunk_ids=(501,)
    )
    assert result.reason_code == "unverified_policy_reference"


def test_gate_rejects_permission_unknown_or_denied():
    result = validate_proposal_draft(
        booking_draft(), facts(contact_permission="unknown"), verified_policy_chunk_ids=(501,)
    )
    assert result.reason_code == "contact_permission_not_permitted"


def test_gate_rejects_stale_intent():
    result = validate_proposal_draft(
        booking_draft(), facts(latest_intent=LeadIntent.FOLLOW_UP), verified_policy_chunk_ids=(501,)
    )
    assert result.reason_code == "latest_intent_not_test_drive"


def test_gate_rejects_unavailable_slot():
    result = validate_proposal_draft(
        booking_draft(slot_id=41), facts(), verified_policy_chunk_ids=(501,)
    )
    assert result.reason_code == "slot_not_available"


def test_model_forbids_approval_and_execution_fields():
    with pytest.raises(ValueError):
        booking_draft(approved_by=7)


def test_follow_up_requires_assignee_and_due_time():
    with pytest.raises(ValueError):
        ActionProposalDraft(
            action_type="create_follow_up_task",
            rationale="A staff follow-up is due.",
            supporting_activity_ids=[101],
            assignee_id=7,
            task_due_at_utc="2026-11-02T10:00:00",
        )


def test_gate_requires_policy_chunk_citation_when_policy_is_required():
    result = validate_proposal_draft(
        booking_draft(policy_chunk_ids=[]), facts(), verified_policy_chunk_ids=(501,)
    )
    assert result.reason_code == "policy_evidence_not_cited"


def test_gate_rejects_test_drive_draft_with_wrong_intent_activity():
    result = validate_proposal_draft(
        booking_draft(supporting_activity_ids=[101, 100], test_drive_intent_activity_id=101),
        facts(supporting_activity_ids=(101, 100), test_drive_intent_activity_id=100),
        verified_policy_chunk_ids=(501,),
    )
    assert result.reason_code == "test_drive_intent_activity_mismatch"


def test_gate_rejects_schema_do_not_contact_permission():
    result = validate_proposal_draft(
        booking_draft(), facts(contact_permission="do_not_contact"),
        verified_policy_chunk_ids=(501,),
    )
    assert result.reason_code == "contact_permission_not_permitted"


def test_gate_rejects_unavailable_listing_staff_slot_combination():
    trusted = facts(
        eligible_booking_combinations=((20, 30, 40), (20, 31, 41)),
        eligible_salesperson_ids=(30, 31),
        available_slot_ids=(40, 41),
    )
    result = validate_proposal_draft(
        booking_draft(salesperson_id=30, slot_id=41),
        trusted,
        verified_policy_chunk_ids=(501,),
    )
    assert result.reason_code == "booking_combination_not_available"


def test_gate_rejects_follow_up_due_time_in_the_past():
    draft = ActionProposalDraft(
        action_type="create_follow_up_task",
        rationale="A staff follow-up is due.",
        supporting_activity_ids=[101],
        assignee_id=7,
        task_title="Review buyer options",
        task_due_at_utc="2026-11-01T10:00:00+00:00",
    )
    trusted = facts(
        latest_intent=LeadIntent.FOLLOW_UP,
        test_drive_intent_activity_id=None,
        policy_evidence_required=False,
        as_of_utc=datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc),
    )
    result = validate_proposal_draft(draft, trusted)
    assert result.reason_code == "follow_up_due_time_not_future"
