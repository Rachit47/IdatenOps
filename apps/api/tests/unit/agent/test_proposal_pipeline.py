import json
from datetime import date

from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_context import TrustedProposalFacts
from idatenops.agent.proposal_pipeline import prepare_proposal
from idatenops.agent.policy_evidence import EvidenceStatus


class FakeContextProvider:
    def __init__(self, facts):
        self.facts = facts

    def load_for_lead(self, *, lead_id, supporting_activity_ids, intent):
        return self.facts


class FakeRetriever:
    def retrieve(self, query, *, as_of, top_k=5, overfetch_factor=4):
        from types import SimpleNamespace
        citation = SimpleNamespace(
            document_code="POL-TEST", title="Test Drive Policy",
            version_label="v1", section_title="Booking", policy_chunk_id=501,
        )
        evidence = SimpleNamespace(citation=citation, chunk_text="Approved test-drive rule.")
        return SimpleNamespace(
            evidence=(evidence,), no_evidence_reason=None,
            candidate_count=2, verified_count=1,
        )


class FakeLLM:
    def __init__(self, content):
        self.content = content

    def generate_structured(self, *, messages, response_schema):
        return self.content


def make_facts(**changes):
    values = dict(
        lead_id=5,
        recorded_activity_ids=(11,),
        supporting_activity_ids=(11,),
        test_drive_intent_activity_id=11,
        latest_intent=LeadIntent.TEST_DRIVE,
        contact_permission="permitted",
        eligible_listing_ids=(21,),
        eligible_salesperson_ids=(31,),
        available_slot_ids=(41,),
        eligible_booking_combinations=((21, 31, 41),),
        policy_evidence_required=True,
    )
    values.update(changes)
    return TrustedProposalFacts(**values)


def test_pipeline_connects_policy_evidence_facts_and_structured_draft():
    response = json.dumps({"proposal": {
        "action_type": "book_test_drive",
        "rationale": "The buyer requested a test drive.",
        "supporting_activity_ids": [11],
        "test_drive_intent_activity_id": 11,
        "policy_chunk_ids": [501],
        "listing_id": 21,
        "salesperson_id": 31,
        "slot_id": 41,
    }})
    result = prepare_proposal(
        lead_id=5,
        intent=LeadIntent.TEST_DRIVE,
        supporting_activity_ids=(11,),
        activity_summary="Buyer asked for a test drive.",
        as_of=date(2026, 11, 1),
        context_provider=FakeContextProvider(make_facts()),
        llm_provider=FakeLLM(response),
        policy_retriever=FakeRetriever(),
        policy_question="What approved test-drive policy applies?",
    )
    assert result.draft is not None
    assert result.gate is not None and result.gate.allowed
    assert result.evidence_status is EvidenceStatus.FOUND
    assert result.verified_policy_chunk_ids == (501,)


def test_pipeline_stops_when_required_policy_evidence_is_missing():
    class EmptyRetriever:
        def retrieve(self, query, *, as_of, top_k=5, overfetch_factor=4):
            from types import SimpleNamespace
            return SimpleNamespace(evidence=(), no_evidence_reason="no_current_approved_evidence",
                                   candidate_count=4, verified_count=0)

    result = prepare_proposal(
        lead_id=5,
        intent=LeadIntent.TEST_DRIVE,
        supporting_activity_ids=(11,),
        activity_summary="Buyer asked for a test drive.",
        as_of=date(2026, 11, 1),
        context_provider=FakeContextProvider(make_facts()),
        llm_provider=FakeLLM('{"proposal": null}'),
        policy_retriever=EmptyRetriever(),
        policy_question="What approved test-drive policy applies?",
    )
    assert result.draft is None
    assert result.failure_code == "required_policy_evidence_unavailable"
    assert result.evidence_status is EvidenceStatus.NOT_FOUND


def test_pipeline_rejects_mismatched_trusted_context_before_model_call():
    class NeverCallLLM:
        def generate_structured(self, **kwargs):
            raise AssertionError("LLM must not run for mismatched facts")

    result = prepare_proposal(
        lead_id=5,
        intent=LeadIntent.TEST_DRIVE,
        supporting_activity_ids=(11,),
        activity_summary="Buyer asked for a test drive.",
        as_of=date(2026, 11, 1),
        context_provider=FakeContextProvider(make_facts(latest_intent=LeadIntent.FOLLOW_UP)),
        llm_provider=NeverCallLLM(),
        policy_retriever=FakeRetriever(),
        policy_question="What approved test-drive policy applies?",
    )
    assert result.failure_code == "trusted_context_mismatch"
