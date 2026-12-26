"""Tests for Agent Savitar's investigation workflow."""

import asyncio
import json
from unittest.mock import Mock

import pytest

pytest.importorskip("langgraph")

from idatenops.agent.tools.lead_activity_tool import LeadActivityHistoryInput
from idatenops.agent.tools.registry import AgentTool, ToolRegistry
from idatenops.agent.workflow import create_activity_investigation_graph
from idatenops.leads.lead_models import (
    ActivityDirection,
    ActivityType,
    LeadActivityEvidence,
)


class FakeProvider:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def generate_structured(self, *, messages, response_schema):
        self.calls += 1
        return json.dumps(self.response)


class FakeTraceRecorder:
    def __init__(self):
        self.events = []
        self.started = []
        self.finished = []

    def start_run(self, **kwargs):
        self.started.append(kwargs)
        return 7001

    def record_event(self, **kwargs):
        self.events.append(kwargs)
        return len(self.events)

    def finish_run(self, **kwargs):
        self.finished.append(kwargs)


def make_registry(handler):
    return ToolRegistry([
        AgentTool(
            name="get_lead_activity_history",
            description="Read recent activity history for one lead.",
            input_model=LeadActivityHistoryInput,
            handler=handler,
        )
    ])


def test_workflow_returns_activity_evidence():
    session = Mock()
    activity = LeadActivityEvidence(
        activity_id=901,
        lead_id=101,
        activity_type=ActivityType.TEST_DRIVE_REQUESTED,
        direction=ActivityDirection.INBOUND,
        occurred_at_utc="2026-10-25T10:30:00+00:00",
        summary_text="Please arrange a test drive.",
    )
    tool = Mock(return_value=[activity])
    trace = FakeTraceRecorder()
    graph = create_activity_investigation_graph(
        session,
        tool_registry=make_registry(tool),
        trace_recorder=trace,
    )

    result = asyncio.run(graph.ainvoke({"lead_id": 101}))

    assert result["status"] == "completed"
    assert result["tool_calls"] == 1
    assert result.get("error_codes", []) == []
    assert result["activity_references"][0]["activity_id"] == 901
    assert result["intent"] == "test_drive"
    assert result["supporting_activity_ids"] == [901]
    assert "activity_evidence" not in result
    assert "Please arrange a test drive." not in str(result)
    assert result["agent_run_id"] == 7001
    assert trace.started[0]["run_type"] == "single_lead_investigation"
    assert trace.finished[0]["run_status"].value == "succeeded"
    assert any(
        event["event_type"].value == "tool_call"
        and event["event_status"].value == "succeeded"
        for event in trace.events
    )
    assert not any(
        event["event_type"].value == "model_call"
        for event in trace.events
    )
    tool.assert_called_once()


def test_workflow_stops_for_invalid_lead_id():
    session = Mock()
    tool = Mock()
    graph = create_activity_investigation_graph(
        session,
        tool_registry=make_registry(tool),
    )

    result = asyncio.run(graph.ainvoke({"lead_id": -1}))

    assert result["status"] == "failed"
    assert result["error_codes"] == ["invalid_lead_id"]
    assert result["tool_calls"] == 0
    tool.assert_not_called()


def test_workflow_returns_safe_error_on_tool_failure():
    session = Mock()
    tool = Mock(side_effect=RuntimeError("private database detail"))
    graph = create_activity_investigation_graph(
        session,
        tool_registry=make_registry(tool),
    )

    result = asyncio.run(graph.ainvoke({"lead_id": 101}))

    assert result["status"] == "failed"
    assert result["error_codes"] == ["activity_history_retrieval_failed"]
    assert "private database detail" not in str(result)


def test_workflow_stops_safely_when_provider_fails():
    session = Mock()
    activity = LeadActivityEvidence(
        activity_id=904,
        lead_id=101,
        activity_type=ActivityType.MESSAGE_RECEIVED,
        direction=ActivityDirection.INBOUND,
        occurred_at_utc="2026-10-25T10:30:00+00:00",
        summary_text="Can I test drive this car?",
    )
    provider = Mock()
    provider.generate_structured.side_effect = RuntimeError(
        "private provider detail"
    )
    tool = Mock(return_value=[activity])
    graph = create_activity_investigation_graph(
        session,
        provider=provider,
        tool_registry=make_registry(tool),
    )

    result = asyncio.run(graph.ainvoke({"lead_id": 101}))

    assert result["status"] == "failed"
    assert result["error_codes"] == ["intent_classification_failed"]
    assert "private provider detail" not in str(result)


def test_workflow_uses_injected_provider_for_free_text():
    session = Mock()
    activity = LeadActivityEvidence(
        activity_id=905,
        lead_id=101,
        activity_type=ActivityType.MESSAGE_RECEIVED,
        direction=ActivityDirection.INBOUND,
        occurred_at_utc="2026-10-25T10:30:00+00:00",
        summary_text="Could I test drive it tomorrow?",
    )
    provider = FakeProvider({
        "signals": [
            {"activity_id": 905, "signal": "test_drive_requested"}
        ]
    })
    tool = Mock(return_value=[activity])
    trace = FakeTraceRecorder()
    graph = create_activity_investigation_graph(
        session,
        provider=provider,
        tool_registry=make_registry(tool),
        trace_recorder=trace,
    )

    result = asyncio.run(graph.ainvoke({"lead_id": 101}))

    assert result["status"] == "completed"
    assert result["intent"] == "test_drive"
    assert provider.calls == 1
    model_events = [
        event for event in trace.events
        if event["event_type"].value == "model_call"
    ]
    assert [event["event_status"].value for event in model_events] == [
        "started", "succeeded"
    ]


class FakeAsyncMCPClient:
    def __init__(self, activity):
        self.activity = activity
        self.called_tool = None
        self.called_arguments = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    async def list_tools(self):
        from types import SimpleNamespace
        return SimpleNamespace(
            tools=[SimpleNamespace(
                name="get_lead_activity_history",
                input_schema={
                    "type": "object",
                    "required": ["lead_id"],
                    "properties": {
                        "lead_id": {"type": "integer", "exclusiveMinimum": 0},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                    },
                },
            )]
        )

    async def call_tool(self, name, arguments):
        from types import SimpleNamespace
        self.called_tool = name
        self.called_arguments = arguments
        return SimpleNamespace(
            is_error=False,
            structured_content={
                "success": True,
                "lead_id": self.activity["lead_id"],
                "activities": [self.activity],
            },
        )


def test_workflow_uses_async_mcp_client_without_a_shared_db_session():
    activity = {
        "activity_id": 990,
        "lead_id": 101,
        "activity_type": "test_drive_requested",
        "direction": "inbound",
        "occurred_at_utc": "2026-10-25T10:30:00+00:00",
        "summary_text": "",
        "unstructured_note": None,
    }
    mcp_client = FakeAsyncMCPClient(activity)
    trace = FakeTraceRecorder()
    graph = create_activity_investigation_graph(
        provider=Mock(),
        trace_recorder=trace,
        tool_transport="mcp",
        mcp_server_url="http://localhost:8000/mcp",
        mcp_client_factory=lambda _: mcp_client,
    )

    result = asyncio.run(graph.ainvoke({"lead_id": 101}))

    assert result["status"] == "completed"
    assert result["intent"] == "test_drive"
    assert result["activity_references"][0]["activity_id"] == 990
    assert mcp_client.called_tool == "get_lead_activity_history"
    assert mcp_client.called_arguments == {"lead_id": 101, "limit": 50}
    assert any(
        event["event_type"].value == "tool_call"
        and event["event_status"].value == "succeeded"
        for event in trace.events
    )


def test_mcp_workflow_requires_a_configured_server_url():
    try:
        create_activity_investigation_graph(tool_transport="mcp")
    except ValueError as exc:
        assert "mcp_server_url is required" in str(exc)
    else:
        raise AssertionError("MCP mode must require an explicit server URL")


def test_mcp_workflow_rejects_a_shared_database_session():
    try:
        create_activity_investigation_graph(
            session=Mock(),
            tool_transport="mcp",
            mcp_server_url="http://localhost:8000/mcp",
        )
    except ValueError as exc:
        assert "Do not pass a SQLAlchemy session" in str(exc)
    else:
        raise AssertionError("MCP mode must own its database session boundary")


def test_mcp_workflow_reads_server_url_from_trusted_environment(monkeypatch):
    monkeypatch.setenv(
        "IDATENOPS_MCP_SERVER_URL",
        "http://localhost:8000/mcp",
    )
    graph = create_activity_investigation_graph(tool_transport="mcp")
    assert graph is not None
