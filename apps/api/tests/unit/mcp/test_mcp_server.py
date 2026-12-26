"""Tests for the IdatenOps MCP server boundary."""

import asyncio
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from idatenops.mcp.server import execute_activity_history_tool


def make_session_scope(session, closed):
    @contextmanager
    def session_scope():
        try:
            yield session
        finally:
            closed.append(True)

    return session_scope


def test_activity_tool_executes_through_registry_and_closes_session():
    session = object()
    closed = []
    registry = Mock()
    registry.execute.return_value = SimpleNamespace(
        success=True,
        result=[{"activity_id": 7, "activity_type": "inbound_enquiry"}],
        error_code=None,
    )

    result = execute_activity_history_tool(
        lead_id=25,
        limit=10,
        registry=registry,
        session_scope_factory=make_session_scope(session, closed),
    )

    assert result == {
        "success": True,
        "lead_id": 25,
        "activities": [
            {"activity_id": 7, "activity_type": "inbound_enquiry"}
        ],
    }
    registry.execute.assert_called_once_with(
        tool_name="get_lead_activity_history",
        arguments={"lead_id": 25, "limit": 10},
        session=session,
    )
    assert closed == [True]


def test_registry_failure_returns_safe_error_and_closes_session():
    closed = []
    registry = Mock()
    registry.execute.return_value = SimpleNamespace(
        success=False,
        result=None,
        error_code="tool_execution_failed",
    )

    result = execute_activity_history_tool(
        lead_id=25,
        limit=50,
        registry=registry,
        session_scope_factory=make_session_scope(object(), closed),
    )

    assert result == {
        "success": False,
        "error_code": "tool_execution_failed",
        "activities": [],
    }
    assert closed == [True]


def test_session_open_failure_does_not_expose_exception_details():
    registry = Mock()

    def broken_session_scope():
        raise RuntimeError("private mysql password=secret")

    result = execute_activity_history_tool(
        lead_id=25,
        limit=50,
        registry=registry,
        session_scope_factory=broken_session_scope,
    )

    assert result == {
        "success": False,
        "error_code": "tool_execution_failed",
        "activities": [],
    }
    assert "secret" not in str(result)
    registry.execute.assert_not_called()


def test_mcp_sdk_tool_discovery_and_execution_in_process():
    pytest.importorskip("mcp")

    from mcp import Client

    from idatenops.mcp.server import build_mcp_server

    session = object()
    closed = []
    registry = Mock()
    registry.execute.return_value = SimpleNamespace(
        success=True,
        result=[{"activity_id": 7}],
        error_code=None,
    )
    server = build_mcp_server(
        registry=registry,
        session_scope_factory=make_session_scope(session, closed),
    )

    async def exercise_server():
        async with Client(server) as client:
            listed = await client.list_tools()
            assert [tool.name for tool in listed.tools] == [
                "get_lead_activity_history",
                "get_lead_proposal_context",
            ]

            response = await client.call_tool(
                "get_lead_activity_history",
                {"lead_id": 25, "limit": 5},
            )
            assert response.is_error is False
            assert response.structured_content["success"] is True
            assert response.structured_content["lead_id"] == 25

    asyncio.run(exercise_server())
    assert closed == [True]


def test_mcp_sdk_rejects_invalid_arguments_before_handler_runs():
    pytest.importorskip("mcp")

    from mcp import Client

    from idatenops.mcp.server import build_mcp_server

    session_factory = Mock()
    registry = Mock()
    server = build_mcp_server(
        registry=registry,
        session_scope_factory=session_factory,
    )

    async def exercise_server():
        async with Client(server) as client:
            response = await client.call_tool(
                "get_lead_activity_history",
                {"lead_id": -25, "limit": 5},
            )
            assert response.is_error is True

    asyncio.run(exercise_server())
    session_factory.assert_not_called()
    registry.execute.assert_not_called()


def test_execute_proposal_context_tool_returns_only_safe_backend_facts(monkeypatch):
    from datetime import datetime, timezone

    from idatenops.agent.models import LeadIntent
    from idatenops.agent.proposal_context import TrustedProposalFacts
    from idatenops.mcp import server as server_module

    class FakeProvider:
        def __init__(self, session_scope_factory):
            self.session_scope_factory = session_scope_factory

        def load_for_lead(self, *, lead_id, supporting_activity_ids, intent):
            assert lead_id == 12
            assert supporting_activity_ids == [101]
            assert intent is LeadIntent.TEST_DRIVE
            return TrustedProposalFacts(
                lead_id=12,
                recorded_activity_ids=(101,),
                supporting_activity_ids=(101,),
                latest_intent=LeadIntent.TEST_DRIVE,
                contact_permission="permitted",
                eligible_listing_ids=(20,),
                eligible_salesperson_ids=(30,),
                available_slot_ids=(40,),
                eligible_booking_combinations=((20, 30, 40),),
                policy_evidence_required=True,
                as_of_utc=datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc),
                test_drive_intent_activity_id=101,
            )

    monkeypatch.setattr(server_module, "MySQLProposalContextProvider", FakeProvider)
    result = server_module.execute_proposal_context_tool(
        lead_id=12,
        supporting_activity_ids=[101],
        intent="test_drive",
        session_scope_factory=lambda: None,
    )

    assert result["success"] is True
    assert result["eligible_booking_combinations"] == [[20, 30, 40]]
    assert result["test_drive_intent_activity_id"] == 101
    assert "summary_text" not in result
    assert "unstructured_note" not in result


def test_execute_proposal_context_tool_hides_internal_errors(monkeypatch):
    from idatenops.mcp import server as server_module

    class BrokenProvider:
        def __init__(self, session_scope_factory):
            raise RuntimeError("secret database URL")

    monkeypatch.setattr(server_module, "MySQLProposalContextProvider", BrokenProvider)
    result = server_module.execute_proposal_context_tool(
        lead_id=12,
        supporting_activity_ids=[101],
        intent="follow_up",
        session_scope_factory=lambda: None,
    )

    assert result == {"success": False, "error_code": "trusted_context_unavailable"}
    assert "secret" not in str(result)
