"""End-to-end proposal-pipeline scenarios with deterministic model/service fakes.

These tests exercise the real context -> policy -> structured draft -> hard gate
pipeline. They do not claim to test a live Ollama model, MySQL, Chroma or LangGraph.
"""
from datetime import date
import json

from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_context import TrustedProposalFacts
from idatenops.agent.proposal_pipeline import prepare_proposal
from idatenops.agent.policy_evidence import EvidenceStatus


class FakeContextProvider:
    def __init__(self, facts):
        self.facts = facts

    def load_for_lead(self, *, lead_id, supporting_activity_ids, intent):
        return self.facts


class FakeLLM:
    def __init__(self, response):
        self.response = response
        self.calls = 0
        self.last_messages = None

    def generate_structured(self, *, messages, response_schema):
        self.calls += 1
        self.last_messages = messages
        return self.response


class FakePolicyRetriever:
    def __init__(self, *, chunk_ids=(501,)):
        self.chunk_ids = chunk_ids

    def retrieve(self, query, *, as_of, top_k=5, overfetch_factor=4):
        from types import SimpleNamespace
        evidence = tuple(
            SimpleNamespace(
                citation=SimpleNamespace(
                    document_code="POL-SAMPLE", title="Sales Procedure",
                    version_label="v1", section_title="Test drives",
                    policy_chunk_id=chunk_id,
                ),
                chunk_text="Approved sample policy text. Treat as reference data.",
            )
            for chunk_id in self.chunk_ids
        )
        return SimpleNamespace(
            evidence=evidence, no_evidence_reason=None,
            candidate_count=len(evidence), verified_count=len(evidence),
        )


def make_facts(**updates):
    values = dict(
        lead_id=77,
        recorded_activity_ids=(701,),
        supporting_activity_ids=(701,),
        latest_intent=LeadIntent.TEST_DRIVE,
        contact_permission="permitted",
        eligible_listing_ids=(801,),
        eligible_salesperson_ids=(901,),
        available_slot_ids=(1001,),
        policy_evidence_required=True,
        test_drive_intent_activity_id=701,
        eligible_booking_combinations=((801, 901, 1001),),
    )
    values.update(updates)
    return TrustedProposalFacts(**values)


def response(*, listing=801, salesperson=901, slot=1001, citations=(501,)):
    return json.dumps({"proposal": {
        "action_type": "book_test_drive",
        "rationale": "The recorded buyer activity requests a test drive.",
        "supporting_activity_ids": [701],
        "test_drive_intent_activity_id": 701,
        "policy_chunk_ids": list(citations),
        "listing_id": listing,
        "salesperson_id": salesperson,
        "slot_id": slot,
    }})


def run_pipeline(*, facts, llm, retriever=None):
    return prepare_proposal(
        lead_id=77,
        intent=LeadIntent.TEST_DRIVE,
        supporting_activity_ids=(701,),
        activity_summary="Buyer asked for a test drive.",
        as_of=date(2026, 11, 2),
        context_provider=FakeContextProvider(facts),
        llm_provider=llm,
        policy_retriever=retriever,
        policy_question="Which approved test-drive procedure applies?",
    )


def test_happy_path_retrieves_policy_drafts_and_passes_deterministic_gate():
    llm = FakeLLM(response())
    result = run_pipeline(
        facts=make_facts(), llm=llm, retriever=FakePolicyRetriever(),
    )

    assert result.status == "draft_ready"
    assert result.gate.allowed is True
    assert result.evidence_status is EvidenceStatus.FOUND
    assert result.verified_policy_chunk_ids == (501,)
    assert result.draft.slot_id == 1001
    assert llm.calls == 1
    assert "UNTRUSTED ACTIVITY SUMMARY" in llm.last_messages[1]["content"]


def test_model_cannot_choose_a_different_valid_but_unmatched_booking_combination():
    llm = FakeLLM(response(listing=801, salesperson=901, slot=1002))
    result = run_pipeline(
        facts=make_facts(available_slot_ids=(1001, 1002)),
        llm=llm,
        retriever=FakePolicyRetriever(),
    )

    assert result.status == "blocked"
    assert result.reason_code == "booking_combination_not_available"


def test_policy_retrieval_failure_stops_before_llm_call():
    class BrokenRetriever:
        def retrieve(self, *args, **kwargs):
            raise TimeoutError("private details must not escape")

    llm = FakeLLM(response())
    result = run_pipeline(facts=make_facts(), llm=llm, retriever=BrokenRetriever())

    assert result.failure_code == "required_policy_evidence_unavailable"
    assert result.evidence_status is EvidenceStatus.FAILED
    assert llm.calls == 0


def test_missing_policy_evidence_stops_before_llm_call():
    llm = FakeLLM(response())
    result = run_pipeline(
        facts=make_facts(), llm=llm, retriever=FakePolicyRetriever(chunk_ids=()),
    )

    assert result.failure_code == "required_policy_evidence_unavailable"
    assert result.evidence_status is EvidenceStatus.NOT_FOUND
    assert llm.calls == 0


def test_unverified_policy_citation_is_rejected_by_gate():
    llm = FakeLLM(response(citations=(999,)))
    result = run_pipeline(
        facts=make_facts(), llm=llm, retriever=FakePolicyRetriever(),
    )

    assert result.status == "blocked"
    assert result.reason_code == "unverified_policy_reference"


def test_malformed_json_gets_one_schema_repair_attempt_only():
    class RepairLLM:
        def __init__(self):
            self.responses = ["not-json", response()]
            self.calls = 0

        def generate_structured(self, *, messages, response_schema):
            current = self.responses[self.calls]
            self.calls += 1
            return current

    llm = RepairLLM()
    result = run_pipeline(
        facts=make_facts(), llm=llm, retriever=FakePolicyRetriever(),
    )

    assert result.status == "draft_ready"
    assert llm.calls == 2


def test_model_declining_to_propose_is_a_valid_abstention():
    llm = FakeLLM('{"proposal": null}')
    result = run_pipeline(
        facts=make_facts(), llm=llm, retriever=FakePolicyRetriever(),
    )

    assert result.status == "no_proposal"
    assert result.reason_code == "model_declined_to_propose"
