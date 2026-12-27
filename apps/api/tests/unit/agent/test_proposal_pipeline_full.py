from datetime import date

from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_context import TrustedProposalFacts
from idatenops.agent.proposal_drafting import draft_action_proposal
from idatenops.agent.proposal_gate import validate_proposal_draft
from idatenops.agent.proposal_models import ActionProposalDraft
from idatenops.agent.proposal_pipeline import prepare_proposal


class FakeContext:
    def __init__(self, facts): self.facts = facts
    def load_for_lead(self, *, lead_id, supporting_activity_ids, intent): return self.facts


class FakeLLM:
    def __init__(self, responses): self.responses = list(responses); self.calls = 0
    def generate_structured(self, *, messages, response_schema):
        self.calls += 1
        return self.responses.pop(0)


def facts(**overrides):
    values = dict(
        lead_id=7, recorded_activity_ids=(101,), supporting_activity_ids=(101,),
        test_drive_intent_activity_id=101,
        latest_intent=LeadIntent.TEST_DRIVE, contact_permission="permitted",
        eligible_listing_ids=(20,), eligible_salesperson_ids=(30,),
        available_slot_ids=(40,),
        eligible_booking_combinations=((20, 30, 40),),
        verified_policy_chunk_ids=(501,),
        policy_evidence_required=False,
    )
    values.update(overrides)
    return TrustedProposalFacts(**values)


def test_valid_test_drive_draft_passes_gate():
    draft = ActionProposalDraft(
        action_type="book_test_drive", rationale="Buyer asked for a test drive.",
        supporting_activity_ids=[101], test_drive_intent_activity_id=101, listing_id=20, salesperson_id=30, slot_id=40,
    )
    result = validate_proposal_draft(draft, facts())
    assert result.allowed is True


def test_unavailable_slot_is_rejected():
    draft = ActionProposalDraft(
        action_type="book_test_drive", rationale="Buyer asked for a test drive.",
        supporting_activity_ids=[101], test_drive_intent_activity_id=101, listing_id=20, salesperson_id=30, slot_id=41,
    )
    result = validate_proposal_draft(draft, facts())
    assert result.reason_code == "slot_not_available"


def test_pipeline_returns_draft_ready():
    llm = FakeLLM(['{"proposal":{"action_type":"book_test_drive","rationale":"Buyer requested a test drive.","supporting_activity_ids":[101],"test_drive_intent_activity_id":101,"policy_chunk_ids":[],"listing_id":20,"salesperson_id":30,"slot_id":40}}'])
    result = prepare_proposal(
        lead_id=7, supporting_activity_ids=(101,), activity_summary="Buyer asked for a test drive.",
        context_provider=FakeContext(facts()), llm_provider=llm,
    )
    assert result.status == "draft_ready"
    assert result.proposal.slot_id == 40
    assert llm.calls == 1


def test_pipeline_blocks_context_mismatch_before_llm():
    llm = FakeLLM([])
    result = prepare_proposal(
        lead_id=7, supporting_activity_ids=(999,), activity_summary="text",
        context_provider=FakeContext(facts()), llm_provider=llm,
    )
    assert result.reason_code == "trusted_context_mismatch"
    assert llm.calls == 0


def test_model_can_return_no_proposal():
    llm = FakeLLM(['{"proposal":null}'])
    result = prepare_proposal(
        lead_id=7, supporting_activity_ids=(101,), activity_summary="No clear next step.",
        context_provider=FakeContext(facts()), llm_provider=llm,
    )
    assert result.status == "no_proposal"


def test_policy_required_without_retriever_fails_closed():
    llm = FakeLLM([])
    result = prepare_proposal(
        lead_id=7, supporting_activity_ids=(101,), activity_summary="text",
        context_provider=FakeContext(facts(policy_evidence_required=True)), llm_provider=llm,
    )
    assert result.reason_code == "required_policy_evidence_unavailable"
    assert llm.calls == 0


def test_trusted_facts_reject_inconsistent_booking_combination():
    import pytest

    with pytest.raises(ValueError, match="Booking combination listing must be eligible"):
        facts(eligible_booking_combinations=((999, 30, 40),))
