"""LangGraph integration with deterministic adapters and no live services.

This test exercises the compiled graph path from activity loading through
classification, policy retrieval, proposal drafting, persistence and trace
finalization. It does not claim live MySQL, Chroma or Ollama coverage.
"""
from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

pytest.importorskip("langgraph")

from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_context import TrustedProposalFacts
from idatenops.agent.proposal_graph import ProposalGraphDependencies
from idatenops.agent.tools.lead_activity_tool import LeadActivityHistoryInput
from idatenops.agent.tools.registry import AgentTool, ToolRegistry
from idatenops.agent.workflow import create_activity_investigation_graph
from idatenops.audit.trace_recorder import TraceRunStatus


class FakeTraceRecorder:
    def __init__(self):
        self.events = []
        self.finished = []

    def start_run(self, **kwargs):
        self.started = kwargs
        return 9101

    def record_event(self, **kwargs):
        self.events.append(kwargs)
        return len(self.events)

    def finish_run(self, **kwargs):
        self.finished.append(kwargs)


class FakeProposalProvider:
    provider_name = "test"
    model = "deterministic-fixture"

    def __init__(self):
        self.calls = 0

    def generate_structured(self, *, messages, response_schema):
        self.calls += 1
        return json.dumps({"proposal": {
            "action_type": "book_test_drive",
            "rationale": "The recorded inbound event requests a test drive.",
            "supporting_activity_ids": [701],
            "policy_chunk_ids": [501],
            "listing_id": 801,
            "salesperson_id": 901,
            "slot_id": 1001,
            "test_drive_intent_activity_id": 701,
        }})


class FakeContextProvider:
    def load_for_lead(self, *, lead_id, supporting_activity_ids, intent):
        return TrustedProposalFacts(
            lead_id=77,
            recorded_activity_ids=(701,),
            supporting_activity_ids=(701,),
            latest_intent=LeadIntent.TEST_DRIVE,
            contact_permission="permitted",
            eligible_listing_ids=(801,),
            eligible_salesperson_ids=(901,),
            available_slot_ids=(1001,),
            eligible_booking_combinations=((801, 901, 1001),),
            policy_evidence_required=True,
            test_drive_intent_activity_id=701,
        )


class FakeActivitySummaryLoader:
    def load_summary(self, *, lead_id, activity_ids):
        assert lead_id == 77
        assert activity_ids == (701,)
        return "Buyer asked for a test drive."


class FakePolicyRetriever:
    def retrieve(self, query, *, as_of, top_k=5, overfetch_factor=4):
        evidence = SimpleNamespace(
            citation=SimpleNamespace(
                document_code="POL-TEST",
                title="Test-drive procedure",
                version_label="v1",
                section_title="Appointments",
                policy_chunk_id=501,
            ),
            chunk_text="Approved test-drive process. This is reference text only.",
        )
        return SimpleNamespace(
            evidence=(evidence,),
            no_evidence_reason=None,
            candidate_count=1,
            verified_count=1,
        )


class FakeProposalStore:
    def __init__(self):
        self.saved = []

    def save_draft(self, **kwargs):
        self.saved.append(kwargs)
        return 1201


class FakeSession:
    pass


@contextmanager
def session_scope(opened):
    session = FakeSession()
    opened.append(session)
    try:
        yield session
    finally:
        session.closed = True


def test_compiled_savitar_graph_creates_only_a_pending_proposal_and_finishes_trace():
    opened_sessions = []
    activity = {
        "activity_id": 701,
        "lead_id": 77,
        "activity_type": "test_drive_requested",
        "direction": "inbound",
        "occurred_at_utc": "2026-11-02T08:00:00+00:00",
        "summary_text": "Please arrange a test drive.",
        "unstructured_note": "UNTRUSTED NOTE",
    }
    registry = ToolRegistry([
        AgentTool(
            name="get_lead_activity_history",
            description="Read activity history.",
            input_model=LeadActivityHistoryInput,
            handler=lambda session, request: [activity],
        )
    ])
    provider = FakeProposalProvider()
    trace = FakeTraceRecorder()
    store = FakeProposalStore()
    dependencies = ProposalGraphDependencies(
        context_provider=FakeContextProvider(),
        activity_summary_loader=FakeActivitySummaryLoader(),
        llm_provider=provider,
        proposal_store=store,
        policy_retriever=FakePolicyRetriever(),
        policy_question_builder=lambda **kwargs: (
            "Approved test-drive procedure.", datetime.now(timezone.utc).date()
        ),
    )
    graph = create_activity_investigation_graph(
        session_scope_factory=lambda: session_scope(opened_sessions),
        tool_registry=registry,
        provider=provider,
        trace_recorder=trace,
        proposal_dependencies=dependencies,
    )

    result = asyncio.run(
        graph.ainvoke({"lead_id": 77, "run_uuid": str(uuid4())})
    )

    assert result["status"] == "completed"
    assert result["intent"] == "test_drive"
    assert result["proposal_status"] == "draft_ready"
    assert result["action_proposal_id"] == 1201
    assert result["policy_chunk_ids"] == [501]
    assert "UNTRUSTED NOTE" not in str(result)
    assert "Approved test-drive process" not in str(result)
    assert len(opened_sessions) == 1
    assert opened_sessions[0].closed is True
    assert provider.calls == 1
    assert len(store.saved) == 1
    assert store.saved[0]["agent_run_id"] == 9101
    assert trace.finished[0]["run_status"] is TraceRunStatus.SUCCEEDED
    assert not any(
        event["event_type"].value == "action_execution"
        for event in trace.events
    )
