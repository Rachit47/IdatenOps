"""Tests for Savitar's allowlisted MCP client."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from idatenops.mcp.client import get_lead_activity_history_via_mcp


VALID_ACTIVITY = {
    "activity_id": 7,
    "lead_id": 25,
    "activity_type": "message_received",
    "direction": "inbound",
    "occurred_at_utc": "2026-10-25T10:30:00Z",
    "summary_text": "Please call me about the vehicle.",
    "unstructured_note": None,
}


class FakeMCPClient:
    def __init__(self, *, tools=None, result=None, list_error=None):
        self.tools = tools if tools is not None else [
            SimpleNamespace(
                name="get_lead_activity_history",
                input_schema={
                    "type": "object",
                    "properties": {
                        "lead_id": {"type": "integer", "exclusiveMinimum": 0},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                    },
                    "required": ["lead_id"],
                },
            )
        ]
        self.result = result or SimpleNamespace(
            is_error=False,
            structured_content={
                "success": True,
                "lead_id": 25,
                "activities": [VALID_ACTIVITY],
            },
        )
        self.list_error = list_error
        self.list_tools = AsyncMock()
        self.call_tool = AsyncMock(return_value=self.result)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    async def _list_tools(self):
        if self.list_error:
            raise self.list_error
        return SimpleNamespace(tools=self.tools)


def make_factory(client):
    client.list_tools.side_effect = client._list_tools
    return Mock(return_value=client)


def test_client_calls_only_the_approved_activity_tool():
    client = FakeMCPClient()
    factory = make_factory(client)

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://localhost:8000/mcp",
            lead_id=25,
            limit=10,
            client_factory=factory,
        )
    )

    assert result == {
        "success": True,
        "lead_id": 25,
        "activities": [VALID_ACTIVITY],
    }
    factory.assert_called_once_with("http://localhost:8000/mcp")
    client.call_tool.assert_awaited_once_with(
        "get_lead_activity_history",
        {"lead_id": 25, "limit": 10},
    )


def test_client_does_not_call_unapproved_or_missing_tool():
    client = FakeMCPClient(
        tools=[SimpleNamespace(name="delete_lead", input_schema={"type": "object"})],
    )

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://localhost:8000/mcp",
            lead_id=25,
            client_factory=make_factory(client),
        )
    )

    assert result == {
        "success": False,
        "error_code": "approved_tool_unavailable",
        "activities": [],
    }
    client.call_tool.assert_not_awaited()


def test_client_rejects_invalid_lead_input_before_connecting():
    factory = Mock()

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://localhost:8000/mcp",
            lead_id=-1,
            client_factory=factory,
        )
    )

    assert result["error_code"] == "invalid_arguments"
    factory.assert_not_called()


def test_client_maps_mcp_tool_error_to_safe_result():
    client = FakeMCPClient(
        result=SimpleNamespace(is_error=True, structured_content=None)
    )

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://localhost:8000/mcp",
            lead_id=25,
            client_factory=make_factory(client),
        )
    )

    assert result == {
        "success": False,
        "error_code": "mcp_tool_execution_failed",
        "activities": [],
    }


def test_client_rejects_malformed_or_wrong_lead_response():
    client = FakeMCPClient(
        result=SimpleNamespace(
            is_error=False,
            structured_content={
                "success": True,
                "lead_id": 26,
                "activities": [{**VALID_ACTIVITY, "lead_id": 26}],
            },
        )
    )

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://localhost:8000/mcp",
            lead_id=25,
            client_factory=make_factory(client),
        )
    )

    assert result == {
        "success": False,
        "error_code": "invalid_tool_response",
        "activities": [],
    }


def test_client_hides_connection_exception_details():
    client = FakeMCPClient(list_error=RuntimeError("token=private-secret"))

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://localhost:8000/mcp",
            lead_id=25,
            client_factory=make_factory(client),
        )
    )

    assert result == {
        "success": False,
        "error_code": "mcp_connection_failed",
        "activities": [],
    }
    assert "private-secret" not in str(result)


def test_client_rejects_empty_server_url_before_connecting():
    factory = Mock()

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="  ",
            lead_id=25,
            client_factory=factory,
        )
    )

    assert result["error_code"] == "invalid_server_url"
    factory.assert_not_called()


def test_client_rejects_remote_http_url_before_connecting():
    factory = Mock()

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://untrusted.example:8000/mcp",
            lead_id=25,
            client_factory=factory,
        )
    )

    assert result["error_code"] == "invalid_server_url"
    factory.assert_not_called()


def test_client_rejects_https_host_without_trusted_allowlist():
    factory = Mock()

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="https://mcp.example.com/mcp",
            lead_id=25,
            client_factory=factory,
        )
    )

    assert result["error_code"] == "invalid_server_url"
    factory.assert_not_called()


def test_client_rejects_activity_count_above_requested_limit():
    client = FakeMCPClient(
        result=SimpleNamespace(
            is_error=False,
            structured_content={
                "success": True,
                "lead_id": 25,
                "activities": [VALID_ACTIVITY, {**VALID_ACTIVITY, "activity_id": 8}],
            },
        )
    )

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://localhost:8000/mcp",
            lead_id=25,
            limit=1,
            client_factory=make_factory(client),
        )
    )

    assert result == {
        "success": False,
        "error_code": "invalid_tool_response",
        "activities": [],
    }


def test_client_rejects_duplicate_activity_ids():
    client = FakeMCPClient(
        result=SimpleNamespace(
            is_error=False,
            structured_content={
                "success": True,
                "lead_id": 25,
                "activities": [VALID_ACTIVITY, VALID_ACTIVITY],
            },
        )
    )

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://localhost:8000/mcp",
            lead_id=25,
            limit=10,
            client_factory=make_factory(client),
        )
    )

    assert result == {
        "success": False,
        "error_code": "invalid_tool_response",
        "activities": [],
    }


def test_client_rejects_approved_tool_name_with_wrong_input_schema():
    client = FakeMCPClient(
        tools=[
            SimpleNamespace(
                name="get_lead_activity_history",
                input_schema={
                    "type": "object",
                    "properties": {
                        "lead_id": {"type": "string"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                    },
                    "required": ["lead_id"],
                },
            )
        ]
    )

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://localhost:8000/mcp",
            lead_id=25,
            client_factory=make_factory(client),
        )
    )

    assert result["error_code"] == "approved_tool_unavailable"
    client.call_tool.assert_not_awaited()


def test_client_rejects_approved_tool_without_advertised_schema():
    client = FakeMCPClient(
        tools=[SimpleNamespace(name="get_lead_activity_history")]
    )

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://localhost:8000/mcp",
            lead_id=25,
            client_factory=make_factory(client),
        )
    )

    assert result["error_code"] == "approved_tool_unavailable"
    client.call_tool.assert_not_awaited()


def test_client_rejects_oversized_mcp_response_before_model_parsing():
    oversized_activity = {**VALID_ACTIVITY, "unstructured_note": "x" * (256 * 1024)}
    client = FakeMCPClient(
        result=SimpleNamespace(
            is_error=False,
            structured_content={
                "success": True,
                "lead_id": 25,
                "activities": [oversized_activity],
            },
        )
    )

    result = asyncio.run(
        get_lead_activity_history_via_mcp(
            server_url="http://localhost:8000/mcp",
            lead_id=25,
            client_factory=make_factory(client),
        )
    )

    assert result == {
        "success": False,
        "error_code": "invalid_tool_response",
        "activities": [],
    }
