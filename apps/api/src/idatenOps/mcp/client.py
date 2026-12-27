"""Safe MCP client calls for approved, read-only IdatenOps tools."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Mapping
from typing import Any, AsyncContextManager, Callable, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idatenops.agent.tools.lead_activity_tool import LeadActivityHistoryInput
from idatenops.leads.lead_models import LeadActivityEvidence
from idatenops.infrastructure.workflow_deadline import (
    WorkflowDeadlineExceeded,
    current_workflow_deadline,
)
from idatenops.mcp.security import (
    MCPServerURLValidationError,
    validate_mcp_server_url,
)

logger = logging.getLogger(__name__)

LEAD_ACTIVITY_TOOL_NAME = "get_lead_activity_history"
MAX_MCP_RESPONSE_BYTES = 256 * 1024


class ActivityHistoryMCPResponse(BaseModel):
    """Expected successful response from the lead activity MCP tool."""

    model_config = ConfigDict(extra="forbid", strict=True)

    success: bool
    lead_id: int = Field(gt=0)
    activities: list[LeadActivityEvidence]


class MCPClientLike(Protocol):
    """Small part of the MCP SDK client used by this module."""

    async def list_tools(self) -> Any:
        ...

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
    ) -> Any:
        ...


MCPClientFactory = Callable[[str], AsyncContextManager[MCPClientLike]]


def _has_expected_activity_tool_contract(tool: Any) -> bool:
    """Check the server's advertised input schema before calling the tool.

    A matching name alone is not enough. A server could expose the approved
    name with a different argument contract. This check is a compatibility
    guard, not a replacement for validating the returned data.
    """

    if getattr(tool, "name", None) != LEAD_ACTIVITY_TOOL_NAME:
        return False

    input_schema = getattr(tool, "input_schema", None)
    if not isinstance(input_schema, Mapping):
        return False

    properties = input_schema.get("properties")
    required = input_schema.get("required")
    if input_schema.get("type") != "object":
        return False
    if not isinstance(properties, Mapping) or not isinstance(required, list):
        return False
    if "lead_id" not in required:
        return False

    lead_id_schema = properties.get("lead_id")
    limit_schema = properties.get("limit")
    if not isinstance(lead_id_schema, Mapping):
        return False
    if not isinstance(limit_schema, Mapping):
        return False

    return (
        lead_id_schema.get("type") == "integer"
        and lead_id_schema.get("exclusiveMinimum", 0) >= 0
        and limit_schema.get("type") == "integer"
        and limit_schema.get("minimum", 1) >= 1
        and limit_schema.get("maximum", 100) <= 100
    )


def _default_client_factory(server_url: str) -> Any:
    """Create an MCP SDK client without making the SDK a hard app dependency."""

    try:
        from mcp import Client
    except ImportError as exc:
        raise RuntimeError(
            "The optional MCP SDK is not installed. Install the agent extra."
        ) from exc

    return Client(server_url)


async def get_lead_activity_history_via_mcp(
    *,
    server_url: str,
    lead_id: int,
    limit: int = 50,
    client_factory: MCPClientFactory | None = None,
) -> dict[str, Any]:
    """Call the one approved read-only MCP tool and return checked data.

    The tool name is fixed here. A server cannot make this client call an
    arbitrary tool just by advertising it.
    """

    try:
        request = LeadActivityHistoryInput.model_validate(
            {"lead_id": lead_id, "limit": limit}
        )
    except ValidationError:
        return {
            "success": False,
            "error_code": "invalid_arguments",
            "activities": [],
        }

    try:
        trusted_server_url = validate_mcp_server_url(server_url)
    except MCPServerURLValidationError:
        return {
            "success": False,
            "error_code": "invalid_server_url",
            "activities": [],
        }

    make_client = client_factory or _default_client_factory

    try:
        configured_timeout = float(
            os.getenv("IDATENOPS_MCP_REQUEST_TIMEOUT_SECONDS", "15")
        )
        if not 1 <= configured_timeout <= 120:
            raise ValueError("MCP timeout must be between 1 and 120 seconds")
        deadline = current_workflow_deadline()
        timeout_seconds = (
            min(configured_timeout, deadline.require_time_remaining())
            if deadline is not None else configured_timeout
        )
        async with asyncio.timeout(timeout_seconds):
            async with make_client(trusted_server_url) as client:
                available_tools = await client.list_tools()
                approved_tool = next(
                    (
                        tool
                        for tool in available_tools.tools
                        if getattr(tool, "name", None) == LEAD_ACTIVITY_TOOL_NAME
                    ),
                    None,
                )
                if approved_tool is None or not _has_expected_activity_tool_contract(
                    approved_tool
                ):
                    return {
                        "success": False,
                        "error_code": "approved_tool_unavailable",
                        "activities": [],
                    }

                result = await client.call_tool(
                    LEAD_ACTIVITY_TOOL_NAME,
                    request.model_dump(mode="json", exclude_none=True),
                )

                if result.is_error:
                    return {
                        "success": False,
                        "error_code": "mcp_tool_execution_failed",
                        "activities": [],
                    }

                payload = result.structured_content
                if not isinstance(payload, dict):
                    return {
                        "success": False,
                        "error_code": "invalid_tool_response",
                        "activities": [],
                    }

                # Treat the remote MCP result as untrusted input. The server
                # has its own output cap, but the client must enforce its own
                # limit because the server may be stale, faulty, or hostile.
                try:
                    encoded_payload = json.dumps(
                        payload,
                        ensure_ascii=False,
                        allow_nan=False,
                        separators=(",", ":"),
                    ).encode("utf-8")
                except (TypeError, ValueError, OverflowError):
                    return {
                        "success": False,
                        "error_code": "invalid_tool_response",
                        "activities": [],
                    }
                if len(encoded_payload) > MAX_MCP_RESPONSE_BYTES:
                    return {
                        "success": False,
                        "error_code": "invalid_tool_response",
                        "activities": [],
                    }

                if payload.get("success") is not True:
                    error_code = payload.get("error_code")
                    allowed_errors = {
                        "invalid_arguments",
                        "unknown_tool",
                        "tool_execution_failed",
                    }
                    return {
                        "success": False,
                        "error_code": (
                            error_code
                            if error_code in allowed_errors
                            else "mcp_tool_execution_failed"
                        ),
                        "activities": [],
                    }

                response = ActivityHistoryMCPResponse.model_validate(payload)
                activity_ids = [
                    activity.activity_id for activity in response.activities
                ]
                if (
                    response.lead_id != request.lead_id
                    or len(response.activities) > request.limit
                    or len(activity_ids) != len(set(activity_ids))
                    or any(
                        activity.lead_id != request.lead_id
                        for activity in response.activities
                    )
                ):
                    return {
                        "success": False,
                        "error_code": "invalid_tool_response",
                        "activities": [],
                    }

                return response.model_dump(mode="json")
    except TimeoutError:
        deadline = current_workflow_deadline()
        code = "workflow_deadline_exceeded" if deadline is not None and deadline.remaining_seconds() <= 0 else "mcp_timeout"
        return {"success": False, "error_code": code, "activities": []}
    except ValidationError:
        return {
            "success": False,
            "error_code": "invalid_tool_response",
            "activities": [],
        }
    except Exception as exc:
        logger.warning(
            "MCP activity-history request failed (%s)",
            type(exc).__name__,
        )
        return {
            "success": False,
            "error_code": "mcp_connection_failed",
            "activities": [],
        }
