"""Local API routes for overdue-lead review and Agent Savitar runs.

These routes are local-development endpoints, not production authentication.
The agent can create a pending proposal only. Approval remains a separate
human-operated API call.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from idatenops.api.local_access import require_local_request
from sqlalchemy.orm import Session

from idatenops.infrastructure.database import get_db_session
from idatenops.infrastructure.settings import AppSettings
from idatenops.lead_recovery.overdue_lead_models import OverdueLeadSummary
from idatenops.leads.lead_service import list_overdue_leads
from idatenops.agent.runtime import (
    SavitarRunAlreadyExists,
    SavitarRunNotFound,
    SavitarRunNotResumable,
)

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/lead-recovery",
    tags=["Lead recovery"],
    dependencies=[Depends(require_local_request)],
)


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_uuid: UUID | None = None


class InvestigationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_uuid: UUID
    status: str
    intent: str | None = None
    proposal_status: str | None = None
    proposal_reason_code: str | None = None
    action_proposal_id: int | None = Field(default=None, gt=0)
    activity_count: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    model_calls: int = Field(default=0, ge=0)
    error_codes: list[str] = Field(default_factory=list)


def _settings_from_request(request: Request) -> AppSettings:
    return request.app.state.settings


@router.get("/overdue", response_model=list[OverdueLeadSummary])
def get_overdue_leads(
    session: Annotated[Session, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[OverdueLeadSummary]:
    """Return open leads whose deterministic follow-up deadline has passed."""
    try:
        return list_overdue_leads(session, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/leads/{lead_id}/investigations",
    response_model=InvestigationResponse,
    status_code=status.HTTP_200_OK,
)
async def investigate_lead(
    request: Request,
    body: InvestigationRequest,
    lead_id: Annotated[int, Path(gt=0)],
) -> InvestigationResponse:
    """Run Savitar and return its safe result summary, never an approval."""
    settings = _settings_from_request(request)
    if settings.is_production:
        raise HTTPException(status_code=404, detail="Not found")
    if not settings.enable_mcp or request.app.state.mcp_server is None:
        raise HTTPException(
            status_code=503,
            detail="Agent investigation requires a running local MCP endpoint.",
        )

    try:
        from idatenops.agent.composition import build_proposal_graph_dependencies
        from idatenops.agent.runtime import open_savitar_runtime
        from idatenops.agent.workflow import create_activity_investigation_graph
        from idatenops.knowledge.dependencies import get_policy_knowledge_runtime
        from idatenops.infrastructure.llm_provider import OllamaProvider

        policy_runtime = await asyncio.to_thread(
            get_policy_knowledge_runtime, request
        )
        proposal_dependencies = build_proposal_graph_dependencies(
            policy_runtime=policy_runtime,
            settings=settings,
        )

        async with await open_savitar_runtime(
            graph_builder=lambda checkpointer: create_activity_investigation_graph(
                provider=OllamaProvider(),
                tool_transport="mcp",
                mcp_server_url=settings.mcp_server_url,
                proposal_dependencies=proposal_dependencies,
                checkpointer=checkpointer,
            )
        ) as runtime:
            result = await runtime.run_lead(
                lead_id=lead_id,
                run_uuid=str(body.run_uuid) if body.run_uuid else None,
            )
    except SavitarRunAlreadyExists as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ImportError, RuntimeError, OSError, ValueError) as exc:
        logger.warning("Agent investigation could not start (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Agent investigation is unavailable. Check MySQL, LangGraph, MCP, Chroma and Ollama settings.",
        ) from exc
    except Exception as exc:
        logger.warning("Agent investigation failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Agent investigation did not complete. No business action was executed.",
        ) from exc

    state = result.state
    return InvestigationResponse(
        run_uuid=UUID(result.run_uuid),
        status=str(state.get("status", "failed")),
        intent=state.get("intent"),
        proposal_status=state.get("proposal_status"),
        proposal_reason_code=state.get("proposal_reason_code"),
        action_proposal_id=state.get("action_proposal_id"),
        activity_count=len(state.get("activity_references", [])),
        tool_calls=int(state.get("tool_calls", 0)),
        model_calls=int(state.get("model_calls", 0)),
        error_codes=list(state.get("error_codes", [])),
    )


@router.post(
    "/runs/{run_uuid}/resume",
    response_model=InvestigationResponse,
    status_code=status.HTTP_200_OK,
)
async def resume_investigation(
    request: Request,
    run_uuid: UUID,
) -> InvestigationResponse:
    """Resume a saved technical run; this never resumes human approval."""
    settings = _settings_from_request(request)
    if settings.is_production:
        raise HTTPException(status_code=404, detail="Not found")
    if not settings.enable_mcp or request.app.state.mcp_server is None:
        raise HTTPException(
            status_code=503,
            detail="Agent investigation requires a running local MCP endpoint.",
        )

    try:
        from idatenops.agent.composition import build_proposal_graph_dependencies
        from idatenops.agent.runtime import open_savitar_runtime
        from idatenops.agent.workflow import create_activity_investigation_graph
        from idatenops.knowledge.dependencies import get_policy_knowledge_runtime
        from idatenops.infrastructure.llm_provider import OllamaProvider

        policy_runtime = await asyncio.to_thread(
            get_policy_knowledge_runtime, request
        )
        proposal_dependencies = build_proposal_graph_dependencies(
            policy_runtime=policy_runtime,
            settings=settings,
        )
        async with await open_savitar_runtime(
            graph_builder=lambda checkpointer: create_activity_investigation_graph(
                provider=OllamaProvider(),
                tool_transport="mcp",
                mcp_server_url=settings.mcp_server_url,
                proposal_dependencies=proposal_dependencies,
                checkpointer=checkpointer,
            )
        ) as runtime:
            result = await runtime.resume_run(str(run_uuid))
    except SavitarRunNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SavitarRunNotResumable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ImportError, RuntimeError, OSError, ValueError) as exc:
        logger.warning("Agent resume could not start (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Agent resume is unavailable. Check MySQL, LangGraph, MCP, Chroma and Ollama settings.",
        ) from exc
    except Exception as exc:
        logger.warning("Agent resume failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Agent resume did not complete. No business action was executed.",
        ) from exc

    state = result.state
    return InvestigationResponse(
        run_uuid=UUID(result.run_uuid),
        status=str(state.get("status", "failed")),
        intent=state.get("intent"),
        proposal_status=state.get("proposal_status"),
        proposal_reason_code=state.get("proposal_reason_code"),
        action_proposal_id=state.get("action_proposal_id"),
        activity_count=len(state.get("activity_references", [])),
        tool_calls=int(state.get("tool_calls", 0)),
        model_calls=int(state.get("model_calls", 0)),
        error_codes=list(state.get("error_codes", [])),
    )
