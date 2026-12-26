"""Privacy-safe LangGraph workflow for Agent Savitar.

Raw activity notes are held only in a process-local cache while a node runs.
LangGraph state contains IDs, small status values, and safe activity metadata.
The optional proposal node can save a pending proposal, but never approves or
executes it.
"""
from __future__ import annotations

import asyncio
import logging
import os
from time import perf_counter, time
from typing import Callable, ContextManager, Literal, Protocol
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from idatenops.agent.classification import classify_activity_evidence_with_llm
from idatenops.agent.checkpoint_state import (
    SavitarCheckpointState,
    build_activity_references,
    restore_checkpoint_activities,
)
from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_graph import (
    ProposalGraphDependencies,
    build_proposal_graph_node,
)
from idatenops.agent.tools.registry import ToolRegistry, build_default_tool_registry
from idatenops.audit.trace_recorder import (
    TraceEventStatus,
    TraceEventType,
    TraceRunStatus,
    build_default_trace_recorder,
)
from idatenops.infrastructure.llm_provider import LLMProvider, OllamaProvider
from idatenops.infrastructure.llm_retry import RetryingLLMProvider
from idatenops.infrastructure.workflow_deadline import (
    WorkflowDeadlineExceeded,
    current_workflow_deadline,
)
from idatenops.mcp.client import (
    MCPClientFactory,
    get_lead_activity_history_via_mcp,
)

logger = logging.getLogger(__name__)
SavitarState = SavitarCheckpointState



class TraceRecorderLike(Protocol):
    def start_run(self, **kwargs) -> int: ...
    def record_event(self, **kwargs) -> int: ...
    def finish_run(self, **kwargs) -> None: ...



def create_activity_investigation_graph(
    session: Session | None = None,
    session_scope_factory: Callable[[], ContextManager[Session]] | None = None,
    provider: LLMProvider | None = None,
    tool_registry: ToolRegistry | None = None,
    trace_recorder: TraceRecorderLike | None = None,
    *,
    tool_transport: Literal["registry", "mcp"] = "registry",
    mcp_server_url: str | None = None,
    mcp_client_factory: MCPClientFactory | None = None,
    proposal_dependencies: ProposalGraphDependencies | None = None,
    checkpointer: object | None = None,
):
    """Build the full investigation graph.

    ``checkpointer`` is optional. When supplied, callers should pass a stable
    ``run_uuid`` as the configurable ``thread_id`` for graph.invoke/ainvoke.
    """
    if tool_transport not in {"registry", "mcp"}:
        raise ValueError("tool_transport must be 'registry' or 'mcp'")
    if tool_transport == "registry" and session is None and session_scope_factory is None:
        raise ValueError("Registry transport requires a session or session_scope_factory")
    if session is not None and session_scope_factory is not None:
        raise ValueError("Pass either session or session_scope_factory, not both")

    configured_url = mcp_server_url or os.getenv("IDATENOPS_MCP_SERVER_URL")
    if tool_transport == "mcp" and not configured_url:
        raise ValueError("mcp_server_url is required for MCP transport")
    if tool_transport == "mcp" and session is not None:
        raise ValueError("Do not pass a SQLAlchemy session to MCP transport")

    llm_provider = provider or OllamaProvider()
    registry = tool_registry or build_default_tool_registry()
    recorder = trace_recorder or build_default_trace_recorder()

    # This cache is deliberately outside TypedDict state. It is not checkpointed.
    # If a process restarts, classification reloads activity history by ID/lead.
    raw_activity_cache: dict[str, list[dict[str, object]]] = {}
    proposal_node = (
        build_proposal_graph_node(proposal_dependencies)
        if proposal_dependencies is not None
        else None
    )

    def trace_event(
        *, run_id: int | None, event_type: TraceEventType,
        component_name: str, event_status: TraceEventStatus,
        input_summary: dict[str, object] | None = None,
        output_summary: dict[str, object] | None = None,
        duration_ms: int | None = None,
        error_code: str | None = None,
        error_summary: str | None = None,
    ) -> None:
        if run_id is None:
            return
        try:
            recorder.record_event(
                run_id=run_id, event_type=event_type,
                component_name=component_name, event_status=event_status,
                input_summary=input_summary, output_summary=output_summary,
                duration_ms=duration_ms, error_code=error_code,
                error_summary=error_summary,
            )
        except Exception:
            logger.warning("Trace event could not be stored (%s).", component_name)

    def load_registry_activities(lead_id: int) -> list[dict[str, object]]:
        if session is not None:
            result = registry.execute(
                tool_name="get_lead_activity_history",
                arguments={"lead_id": lead_id},
                session=session,
            )
        elif session_scope_factory is not None:
            scope = session_scope_factory()
            with scope as owned_session:
                result = registry.execute(
                    tool_name="get_lead_activity_history",
                    arguments={"lead_id": lead_id},
                    session=owned_session,
                )
        else:
            raise RuntimeError("Registry transport has no database session scope")
        if not result.success:
            raise RuntimeError(result.error_code or "tool_execution_failed")
        activities = result.result or []
        return [
            item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)
            for item in activities
        ]

    async def load_mcp_activities(lead_id: int) -> list[dict[str, object]]:
        result = await get_lead_activity_history_via_mcp(
            server_url=configured_url or "", lead_id=lead_id,
            limit=50, client_factory=mcp_client_factory,
        )
        if result.get("success") is not True:
            raise RuntimeError(str(result.get("error_code") or "mcp_connection_failed"))
        return list(result["activities"])

    def validate_request(state: SavitarState) -> dict[str, object]:
        started = perf_counter()
        lead_id = state.get("lead_id")
        if isinstance(lead_id, bool) or not isinstance(lead_id, int) or lead_id <= 0:
            return {
                "status": "failed", "error_codes": ["invalid_lead_id"],
                "tool_calls": 0, "model_calls": 0, "reasoning_steps": 0,
            }

        supplied_uuid = state.get("run_uuid")
        if supplied_uuid is None:
            from uuid import uuid4
            run_uuid = str(uuid4())
        else:
            try:
                run_uuid = str(UUID(supplied_uuid))
            except (ValueError, TypeError, AttributeError):
                return {
                    "status": "failed", "error_codes": ["invalid_run_uuid"],
                    "tool_calls": 0, "model_calls": 0, "reasoning_steps": 0,
                }

        run_id = state.get("agent_run_id")
        if run_id is None:
            try:
                run_id = recorder.start_run(
                    run_uuid=run_uuid,
                    run_type="single_lead_investigation",
                    initiated_by="local_operator",
                    model_provider=str(getattr(llm_provider, "provider_name", "unknown")),
                    model_name=str(getattr(llm_provider, "model", "")) or None,
                )
            except Exception:
                logger.warning("Agent trace could not be started.")
                run_id = None

        trace_event(
            run_id=run_id, event_type=TraceEventType.STATE_TRANSITION,
            component_name="validate_request", event_status=TraceEventStatus.SUCCEEDED,
            input_summary={"lead_id": lead_id},
            duration_ms=int((perf_counter() - started) * 1000),
        )
        return {
            "run_uuid": run_uuid,
            "agent_run_id": run_id,
            "status": "investigating",
            "tool_calls": 0,
            "model_calls": 0,
            "reasoning_steps": 0,
            "error_codes": [],
            "run_started_at_epoch": time(),
        }

    def route_after_validation(state: SavitarState) -> Literal["load_activity_history", "finalize_run"]:
        return "finalize_run" if state.get("status") == "failed" else "load_activity_history"

    def store_loaded_activities(
        *, state: SavitarState, activities: list[dict[str, object]],
        started: float,
    ) -> dict[str, object]:
        run_uuid = state["run_uuid"]
        try:
            references = build_activity_references(activities)
        except ValueError:
            return {
                "status": "failed", "activity_references": [],
                "error_codes": ["invalid_tool_response"],
                "tool_calls": state.get("tool_calls", 0) + 1,
            }
        raw_activity_cache[run_uuid] = activities
        trace_event(
            run_id=state.get("agent_run_id"), event_type=TraceEventType.TOOL_CALL,
            component_name="get_lead_activity_history",
            event_status=TraceEventStatus.SUCCEEDED,
            output_summary={
                "activity_count": len(references),
                "activity_ids": [item["activity_id"] for item in references],
                "tool_name": "get_lead_activity_history",
            },
            duration_ms=int((perf_counter() - started) * 1000),
        )
        return {
            "status": "completed", "activity_references": references,
            "tool_calls": state.get("tool_calls", 0) + 1,
        }

    def load_activity_history_registry(state: SavitarState) -> dict[str, object]:
        started = perf_counter()
        trace_event(
            run_id=state.get("agent_run_id"), event_type=TraceEventType.TOOL_CALL,
            component_name="get_lead_activity_history",
            event_status=TraceEventStatus.STARTED,
            input_summary={"lead_id": state["lead_id"], "tool_name": "get_lead_activity_history"},
        )
        try:
            activities = load_registry_activities(state["lead_id"])
            return store_loaded_activities(state=state, activities=activities, started=started)
        except Exception:
            trace_event(
                run_id=state.get("agent_run_id"), event_type=TraceEventType.TOOL_CALL,
                component_name="get_lead_activity_history",
                event_status=TraceEventStatus.FAILED,
                duration_ms=int((perf_counter() - started) * 1000),
                error_code="activity_history_retrieval_failed",
                error_summary="Activity history could not be retrieved.",
            )
            return {
                "status": "failed", "activity_references": [],
                "error_codes": ["activity_history_retrieval_failed"],
                "tool_calls": state.get("tool_calls", 0) + 1,
            }

    async def load_activity_history_mcp(state: SavitarState) -> dict[str, object]:
        started = perf_counter()
        try:
            activities = await load_mcp_activities(state["lead_id"])
            return store_loaded_activities(state=state, activities=activities, started=started)
        except Exception:
            trace_event(
                run_id=state.get("agent_run_id"), event_type=TraceEventType.TOOL_CALL,
                component_name="get_lead_activity_history",
                event_status=TraceEventStatus.FAILED,
                duration_ms=int((perf_counter() - started) * 1000),
                error_code="activity_history_retrieval_failed",
                error_summary="Activity history could not be retrieved.",
            )
            return {
                "status": "failed", "activity_references": [],
                "error_codes": ["activity_history_retrieval_failed"],
                "tool_calls": state.get("tool_calls", 0) + 1,
            }

    async def classify_intent(state: SavitarState) -> dict[str, object]:
        run_uuid = state["run_uuid"]
        activities = raw_activity_cache.pop(run_uuid, None)
        reloaded = activities is None
        if activities is None:
            # A restarted process must use the exact evidence IDs saved in the
            # checkpoint, not a fresh and possibly changed history snapshot.
            try:
                reloaded_activities = (
                    await load_mcp_activities(state["lead_id"])
                    if tool_transport == "mcp"
                    else load_registry_activities(state["lead_id"])
                )
                activities = restore_checkpoint_activities(
                    lead_id=state["lead_id"],
                    activities=reloaded_activities,
                    activity_references=list(state.get("activity_references", [])),
                )
            except Exception:
                return {
                    "status": "failed", "route": "human_review",
                    "error_codes": ["activity_context_reload_failed"],
                }
        started = perf_counter()
        run_id = state.get("agent_run_id")
        provider_name = str(getattr(llm_provider, "provider_name", "unknown"))
        model_name = str(getattr(llm_provider, "model", ""))[:120]

        model_call_count = 0
        max_model_calls = 6

        class TracedProvider:
            def generate_structured(self, *, messages, response_schema):
                nonlocal model_call_count
                if model_call_count >= max_model_calls:
                    raise RuntimeError("Agent model-call budget exhausted")
                model_call_count += 1
                model_started = perf_counter()
                trace_event(
                    run_id=run_id, event_type=TraceEventType.MODEL_CALL,
                    component_name="llm_provider", event_status=TraceEventStatus.STARTED,
                    input_summary={"lead_id": state["lead_id"], "model_provider": provider_name,
                                   **({"model_name": model_name} if model_name else {})},
                )
                try:
                    response = llm_provider.generate_structured(
                        messages=messages, response_schema=response_schema,
                    )
                except Exception:
                    trace_event(
                        run_id=run_id, event_type=TraceEventType.MODEL_CALL,
                        component_name="llm_provider", event_status=TraceEventStatus.FAILED,
                        duration_ms=int((perf_counter() - model_started) * 1000),
                        error_code="llm_provider_error",
                        error_summary="The configured model provider failed.",
                    )
                    raise
                trace_event(
                    run_id=run_id, event_type=TraceEventType.MODEL_CALL,
                    component_name="llm_provider", event_status=TraceEventStatus.SUCCEEDED,
                    duration_ms=int((perf_counter() - model_started) * 1000),
                    output_summary={"status": "succeeded"},
                )
                return response

        try:
            classification = await asyncio.to_thread(
                classify_activity_evidence_with_llm,
            activities,
            RetryingLLMProvider(TracedProvider()),
            )
        except Exception:
            trace_event(
                run_id=run_id, event_type=TraceEventType.STATE_TRANSITION,
                component_name="activity_intent_classification",
                event_status=TraceEventStatus.FAILED,
                duration_ms=int((perf_counter() - started) * 1000),
                error_code="intent_classification_failed",
                error_summary="Activity intent classification failed.",
            )
            return {
                "status": "failed", "route": "human_review",
                "error_codes": ["intent_classification_failed"],
            }

        intent = classification.intent.value
        supporting_ids = classification.supporting_activity_ids
        route = (
            "test_drive" if intent == LeadIntent.TEST_DRIVE.value else
            "follow_up" if intent == LeadIntent.FOLLOW_UP.value else
            "human_review"
        )
        trace_event(
            run_id=run_id, event_type=TraceEventType.STATE_TRANSITION,
            component_name="activity_intent_classification",
            event_status=TraceEventStatus.SUCCEEDED,
            output_summary={"intent": intent, "supporting_activity_ids": supporting_ids, "route": route},
            duration_ms=int((perf_counter() - started) * 1000),
        )
        update: dict[str, object] = {
            "intent": intent,
            "supporting_activity_ids": supporting_ids,
            "route": route,
            "model_calls": state.get("model_calls", 0) + model_call_count,
            "reasoning_steps": state.get("reasoning_steps", 0) + 1,
            "tool_calls": state.get("tool_calls", 0) + (1 if reloaded else 0),
        }
        if route == "human_review":
            update["proposal_status"] = "human_review_required"
            update["proposal_reason_code"] = "intent_requires_human_review"
        elif proposal_node is None:
            update["proposal_status"] = "not_configured"
            update["proposal_reason_code"] = "proposal_dependencies_not_configured"
        return update

    def route_by_intent(state: SavitarState) -> Literal[
        "prepare_proposal", "human_review_required", "proposal_not_configured", "finalize_run"
    ]:
        if state.get("status") == "failed":
            return "finalize_run"
        if state.get("route") == "human_review":
            return "human_review_required"
        if state.get("route") in {"test_drive", "follow_up"}:
            return "prepare_proposal" if proposal_node is not None else "proposal_not_configured"
        return "human_review_required"

    def prepare_proposal(state: SavitarState) -> dict[str, object]:
        assert proposal_node is not None
        started = perf_counter()
        update = proposal_node(state)  # type: ignore[arg-type]
        status = str(update.get("proposal_status", "blocked"))
        reason = str(update.get("proposal_reason_code", ""))
        if status == "draft_ready":
            proposal_route = "proposal_ready"
        elif status == "no_proposal":
            proposal_route = "proposal_not_created"
        elif "policy_evidence" in reason or "retrieval" in reason:
            proposal_route = "proposal_evidence_unavailable"
        else:
            proposal_route = "proposal_blocked"
        trace_event(
            run_id=state.get("agent_run_id"), event_type=TraceEventType.PROPOSAL,
            component_name="prepare_action_proposal",
            event_status=(TraceEventStatus.SUCCEEDED if status == "draft_ready" else TraceEventStatus.SKIPPED),
            output_summary={"status": "completed", "proposal_count": 1 if status == "draft_ready" else 0},
            duration_ms=int((perf_counter() - started) * 1000),
        )
        return {**update, "proposal_route": proposal_route}

    def human_review_required(state: SavitarState) -> dict[str, object]:
        return {
            "proposal_status": "human_review_required",
            "proposal_route": "human_review",
            "proposal_reason_code": state.get("proposal_reason_code", "intent_requires_human_review"),
        }

    def proposal_not_configured(state: SavitarState) -> dict[str, object]:
        return {
            "proposal_status": "not_configured",
            "proposal_route": "proposal_not_configured",
            "proposal_reason_code": "proposal_dependencies_not_configured",
        }

    def route_after_proposal(state: SavitarState) -> Literal[
        "proposal_ready", "proposal_blocked", "proposal_evidence_unavailable", "proposal_not_created"
    ]:
        route = state.get("proposal_route")
        if route == "proposal_ready":
            return "proposal_ready"
        if route == "proposal_not_created":
            return "proposal_not_created"
        if route == "proposal_evidence_unavailable":
            return "proposal_evidence_unavailable"
        return "proposal_blocked"

    def mark_proposal_outcome(state: SavitarState) -> dict[str, object]:
        # A small explicit terminal node makes each outcome visible in the graph.
        return {"proposal_route": state.get("proposal_route", "proposal_blocked")}

    def finalize_run(state: SavitarState) -> dict[str, object]:
        run_uuid = state.get("run_uuid")
        if isinstance(run_uuid, str):
            raw_activity_cache.pop(run_uuid, None)
        run_id = state.get("agent_run_id")
        errors = state.get("error_codes", [])
        status = state.get("status", "failed")
        intent = state.get("intent")
        route = state.get("route")
        summary = {
            "status": "failed" if status == "failed" else "completed",
            "route": route,
            "intent": intent,
            "activity_count": len(state.get("activity_references", [])),
            "proposal_count": 1 if state.get("proposal_status") == "draft_ready" else 0,
        }
        error_code = errors[0] if errors else None
        trace_event(
            run_id=run_id,
            event_type=TraceEventType.ERROR if error_code else TraceEventType.STATE_TRANSITION,
            component_name="finalize_run",
            event_status=TraceEventStatus.FAILED if error_code else TraceEventStatus.SUCCEEDED,
            output_summary={key: value for key, value in summary.items() if key != "proposal_count"},
            error_code=error_code,
            error_summary="Agent investigation did not complete." if error_code else None,
        )
        if run_id is not None:
            try:
                recorder.finish_run(
                    run_id=run_id,
                    run_status=(TraceRunStatus.FAILED if status == "failed" else TraceRunStatus.SUCCEEDED),
                    duration_ms=max(0, int((time() - state.get("run_started_at_epoch", time())) * 1000)),
                    result_summary={key: value for key, value in summary.items() if key != "proposal_count"},
                    error_code=error_code,
                    error_summary="Agent investigation did not complete." if error_code else None,
                )
            except Exception:
                logger.warning("Agent trace could not be finalized.")
        return {}

    builder = StateGraph(SavitarState)
    builder.add_node("validate_request", validate_request)
    builder.add_node(
        "load_activity_history",
        load_activity_history_mcp if tool_transport == "mcp" else load_activity_history_registry,
    )
    builder.add_node("classify_intent", classify_intent)
    if proposal_node is not None:
        builder.add_node("prepare_proposal", prepare_proposal)
        for outcome_node in (
            "proposal_ready", "proposal_blocked",
            "proposal_evidence_unavailable", "proposal_not_created",
        ):
            builder.add_node(outcome_node, mark_proposal_outcome)
    builder.add_node("human_review_required", human_review_required)
    builder.add_node("proposal_not_configured", proposal_not_configured)
    builder.add_node("finalize_run", finalize_run)
    builder.add_edge(START, "validate_request")
    builder.add_conditional_edges(
        "validate_request", route_after_validation,
        {"load_activity_history": "load_activity_history", "finalize_run": "finalize_run"},
    )
    builder.add_conditional_edges(
        "load_activity_history",
        lambda state: "classify" if state.get("status") == "completed" else "finish",
        {"classify": "classify_intent", "finish": "finalize_run"},
    )
    intent_targets = {
        "human_review_required": "human_review_required",
        "proposal_not_configured": "proposal_not_configured",
        "finalize_run": "finalize_run",
    }
    if proposal_node is not None:
        intent_targets["prepare_proposal"] = "prepare_proposal"
    builder.add_conditional_edges(
        "classify_intent",
        route_by_intent,
        intent_targets,
    )
    builder.add_edge("human_review_required", "finalize_run")
    builder.add_edge("proposal_not_configured", "finalize_run")
    if proposal_node is not None:
        builder.add_conditional_edges(
            "prepare_proposal", route_after_proposal,
            {
                "proposal_ready": "proposal_ready",
                "proposal_blocked": "proposal_blocked",
                "proposal_evidence_unavailable": "proposal_evidence_unavailable",
                "proposal_not_created": "proposal_not_created",
            },
        )
        for outcome_node in (
            "proposal_ready", "proposal_blocked",
            "proposal_evidence_unavailable", "proposal_not_created",
        ):
            builder.add_edge(outcome_node, "finalize_run")
    builder.add_edge("finalize_run", END)
    return builder.compile(checkpointer=checkpointer)
