from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_context import TrustedProposalFacts
from idatenops.agent.proposal_graph import (
    ProposalGraphDependencies, build_proposal_graph_node,
)

class FakeContext:
    def load_for_lead(self, *, lead_id, supporting_activity_ids, intent):
        return TrustedProposalFacts(
            lead_id=lead_id,
            recorded_activity_ids=(101,),
            supporting_activity_ids=tuple(supporting_activity_ids),
            test_drive_intent_activity_id=101,
            latest_intent=LeadIntent.TEST_DRIVE,
            contact_permission="permitted",
            eligible_listing_ids=(20,),
            eligible_salesperson_ids=(30,),
            available_slot_ids=(40,),
            eligible_booking_combinations=((20, 30, 40),),
        )

class FakeActivityLoader:
    def load_summary(self, *, lead_id, activity_ids):
        return "Buyer requested a test drive."

class FakeLLM:
    def generate_structured(self, *, messages, response_schema):
        return ('{"proposal":{"action_type":"book_test_drive",'
                '"rationale":"Buyer requested a test drive.",'
                '"supporting_activity_ids":[101],"test_drive_intent_activity_id":101,"policy_chunk_ids":[], '
                '"listing_id":20,"salesperson_id":30,"slot_id":40}}')

class FakeStore:
    def save_draft(self, *, agent_run_id, lead_id, run_uuid, draft, verified_policy_chunk_ids):
        self.received = draft
        return 9001

def test_graph_node_stores_only_safe_proposal_reference():
    store = FakeStore()
    node = build_proposal_graph_node(ProposalGraphDependencies(
        context_provider=FakeContext(),
        activity_summary_loader=FakeActivityLoader(),
        llm_provider=FakeLLM(),
        proposal_store=store,
    ))
    update = node({
        "lead_id": 7,
        "run_uuid": "00000000-0000-4000-8000-000000000123",
        "agent_run_id": 77,
        "intent": "test_drive",
        "supporting_activity_ids": [101],
    })
    assert update["proposal_status"] == "draft_ready"
    assert update["action_proposal_id"] == 9001
    assert "proposal_payload" not in update
    assert "rationale" not in update
    assert store.received.slot_id == 40

def test_graph_node_fails_closed_when_store_is_missing():
    node = build_proposal_graph_node(ProposalGraphDependencies(
        context_provider=FakeContext(),
        activity_summary_loader=FakeActivityLoader(),
        llm_provider=FakeLLM(),
        proposal_store=None,
    ))
    update = node({
        "lead_id": 7,
        "run_uuid": "00000000-0000-4000-8000-000000000123",
        "agent_run_id": 77,
        "intent": "test_drive",
        "supporting_activity_ids": [101],
    })
    assert update["proposal_status"] == "blocked"
    assert update["proposal_reason_code"] == "proposal_persistence_not_configured"
    assert "action_proposal_id" not in update
