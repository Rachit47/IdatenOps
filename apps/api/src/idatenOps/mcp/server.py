"""MCP server exposing approved, read-only IdatenOps tools."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import ContextManager
from contextlib import contextmanager
from typing import Annotated, Any

from pydantic import Field
from sqlalchemy.orm import Session

from idatenops.agent.models import LeadIntent
from idatenops.leads.proposal_context_provider import MySQLProposalContextProvider

from idatenops.agent.tools.registry import (
    ToolRegistry,
    build_default_tool_registry,
)

logger = logging.getLogger(__name__)

SessionScopeFactory = Callable[[], ContextManager[Session]]


def _database_session_scope() -> ContextManager[Session]:
    """Open one database session using the app's existing session provider."""

    from idatenops.infrastructure.database import get_db_session

    return contextmanager(get_db_session)()


def execute_activity_history_tool(
    *,
    lead_id: int,
    limit: int,
    registry: ToolRegistry,
    session_scope_factory: SessionScopeFactory,
) -> dict[str, Any]:
    """Run the registered activity tool and return a safe MCP result."""

    try:
        with session_scope_factory() as session:
            result = registry.execute(
                tool_name="get_lead_activity_history",
                arguments={"lead_id": lead_id, "limit": limit},
                session=session,
            )
    except Exception:
        logger.warning(
            "MCP lead activity retrieval failed for lead_id=%s",
            lead_id,
        )
        return {
            "success": False,
            "error_code": "tool_execution_failed",
            "activities": [],
        }

    if not result.success:
        return {
            "success": False,
            "error_code": result.error_code or "tool_execution_failed",
            "activities": [],
        }

    return {
        "success": True,
        "lead_id": lead_id,
        "activities": result.result,
    }



def execute_proposal_context_tool(
    *,
    lead_id: int,
    supporting_activity_ids: list[int],
    intent: str,
    session_scope_factory: SessionScopeFactory,
) -> dict[str, Any]:
    """Return backend-verified proposal facts through a read-only MCP boundary."""
    try:
        parsed_intent = LeadIntent(intent)
        provider = MySQLProposalContextProvider(session_scope_factory)
        facts = provider.load_for_lead(
            lead_id=lead_id,
            supporting_activity_ids=supporting_activity_ids,
            intent=parsed_intent,
        )
    except Exception:
        logger.warning(
            "MCP proposal context retrieval failed for lead_id=%s",
            lead_id,
        )
        return {"success": False, "error_code": "trusted_context_unavailable"}

    return {
        "success": True,
        "lead_id": facts.lead_id,
        "recorded_activity_ids": list(facts.recorded_activity_ids),
        "supporting_activity_ids": list(facts.supporting_activity_ids),
        "latest_intent": facts.latest_intent.value,
        "contact_permission": facts.contact_permission,
        "eligible_assignee_ids": list(facts.eligible_assignee_ids),
        "eligible_listing_ids": list(facts.eligible_listing_ids),
        "eligible_salesperson_ids": list(facts.eligible_salesperson_ids),
        "available_slot_ids": list(facts.available_slot_ids),
        "eligible_booking_combinations": [list(item) for item in facts.eligible_booking_combinations],
        "open_follow_up_task_ids": list(facts.open_follow_up_task_ids),
        "policy_evidence_required": facts.policy_evidence_required,
        "test_drive_intent_activity_id": facts.test_drive_intent_activity_id,
        "as_of_utc": facts.as_of_utc.isoformat() if facts.as_of_utc else None,
    }

def build_mcp_server(
    *,
    registry: ToolRegistry | None = None,
    session_scope_factory: SessionScopeFactory | None = None,
):
    """Build the IdatenOps MCP server with its fixed read-only tool set.

    The MCP SDK is imported here rather than at module load time. This keeps
    the main FastAPI workspace usable when optional agent dependencies fail.
    """

    try:
        from mcp.server import MCPServer
        from mcp.types import ToolAnnotations
    except ImportError as exc:
        raise RuntimeError(
            "The optional MCP SDK is not installed. Install the agent extra."
        ) from exc

    tool_registry = registry or build_default_tool_registry()
    open_session = session_scope_factory or _database_session_scope
    mcp_server = MCPServer("IdatenOps")

    @mcp_server.tool(
        annotations=ToolAnnotations(
            read_only_hint=True,
            open_world_hint=False,
        )
    )
    def get_lead_activity_history(
        lead_id: Annotated[
            int,
            Field(
                strict=True,
                gt=0,
                description="Positive ID of the lead to investigate.",
            ),
        ],
        limit: Annotated[
            int,
            Field(
                strict=True,
                ge=1,
                le=100,
                description="Maximum number of recent activities to return.",
            ),
        ] = 50,
    ) -> dict[str, Any]:
        """Read recent recorded activity for one lead.

        This tool does not change lead data or contact the buyer.
        """

        return execute_activity_history_tool(
            lead_id=lead_id,
            limit=limit,
            registry=tool_registry,
            session_scope_factory=open_session,
        )

    @mcp_server.tool(
        annotations=ToolAnnotations(
            read_only_hint=True,
            open_world_hint=False,
        )
    )
    def get_lead_proposal_context(
        lead_id: Annotated[int, Field(strict=True, gt=0)],
        supporting_activity_ids: Annotated[
            list[Annotated[int, Field(strict=True, gt=0)]],
            Field(min_length=1, max_length=20),
        ],
        intent: Annotated[
            str,
            Field(pattern="^(test_drive|follow_up|human_review)$"),
        ],
    ) -> dict[str, Any]:
        """Read current backend-verified facts for a proposed lead action.

        This tool does not create proposals, reserve slots, or change records.
        """
        return execute_proposal_context_tool(
            lead_id=lead_id,
            supporting_activity_ids=supporting_activity_ids,
            intent=intent,
            session_scope_factory=open_session,
        )

    return mcp_server
