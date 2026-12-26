"""Lifecycle and restart helpers for the MySQL-checkpointed Savitar graph.

The runtime owns the checkpointer connection, not a request-scoped SQLAlchemy
Session. Human approval remains in the separate approval API.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Callable, Protocol

from idatenops.infrastructure.workflow_deadline import (
    WorkflowDeadline,
    WorkflowDeadlineExceeded,
    configured_workflow_timeout_seconds,
    use_workflow_deadline,
)
from idatenops.agent.checkpointing import (
    MySQLCheckpointResources,
    build_checkpoint_config,
    build_run_input,
    open_mysql_checkpointer,
)


class CheckpointedGraph(Protocol):
    async def ainvoke(self, input, config=None, **kwargs): ...
    async def aget_state(self, config): ...


class SavitarRuntimeError(RuntimeError):
    """Base class for safe runtime lifecycle errors."""


class SavitarRunNotFound(SavitarRuntimeError):
    """No saved checkpoint exists for the requested run UUID."""


class SavitarRunNotResumable(SavitarRuntimeError):
    """The saved run has no pending graph node to continue."""


class SavitarRunAlreadyExists(SavitarRuntimeError):
    """A checkpoint thread already exists for the requested run UUID."""


class SavitarWorkflowDeadlineExceeded(SavitarRuntimeError):
    """The total allowed time for a workflow run was exhausted."""


class SavitarGraphRecursionLimitExceeded(SavitarRuntimeError):
    """LangGraph stopped a run after reaching its graph-step limit."""


@dataclass(frozen=True, slots=True)
class SavitarRunResult:
    run_uuid: str
    state: dict[str, object]


class SavitarGraphRuntime:
    """Invoke and resume one compiled graph using stable checkpoint threads."""

    def __init__(
        self,
        *,
        graph: CheckpointedGraph,
        checkpoint_resources: MySQLCheckpointResources,
        workflow_timeout_seconds: float | None = None,
        recursion_limit: int = 32,
    ) -> None:
        self._graph = graph
        self._checkpoint_resources = checkpoint_resources
        self._workflow_timeout_seconds = (
            workflow_timeout_seconds or configured_workflow_timeout_seconds()
        )
        if isinstance(recursion_limit, bool) or not isinstance(recursion_limit, int) or recursion_limit < 1:
            raise ValueError("recursion_limit must be a positive integer")
        self._recursion_limit = recursion_limit
        self._closed = False

    async def run_lead(self, lead_id: int, run_uuid: str | None = None) -> SavitarRunResult:
        self._ensure_open()
        graph_input = build_run_input(lead_id=lead_id, run_uuid=run_uuid)
        stable_run_uuid = str(graph_input["run_uuid"])
        config = build_checkpoint_config(
            stable_run_uuid, recursion_limit=self._recursion_limit
        )
        existing = await self._graph.aget_state(config)
        if existing is not None and getattr(existing, "values", None):
            raise SavitarRunAlreadyExists("This Agent Savitar run UUID already has saved state")
        result = await self._invoke_with_deadline(
            graph_input, config, self._workflow_timeout_seconds
        )
        return SavitarRunResult(run_uuid=stable_run_uuid, state=dict(result or {}))

    async def resume_run(self, run_uuid: str) -> SavitarRunResult:
        """Continue from the latest saved node after a process or node failure.

        This method resumes technical execution only. It never approves a
        proposal, resumes a human decision, or executes a proposed action.
        """
        self._ensure_open()
        config = build_checkpoint_config(
            run_uuid, recursion_limit=self._recursion_limit
        )
        snapshot = await self._graph.aget_state(config)
        if snapshot is None or not getattr(snapshot, "values", None):
            raise SavitarRunNotFound("No saved Agent Savitar run was found")
        pending_nodes = tuple(getattr(snapshot, "next", ()) or ())
        if not pending_nodes:
            raise SavitarRunNotResumable("The saved Agent Savitar run is already complete")
        started_at = getattr(snapshot, "values", {}).get("run_started_at_epoch")
        timeout = self._workflow_timeout_seconds
        if isinstance(started_at, (int, float)):
            import time
            timeout = max(0.0, timeout - max(0.0, time.time() - started_at))
        if timeout <= 0:
            raise SavitarWorkflowDeadlineExceeded(
                "The Agent Savitar workflow deadline expired"
            )
        result = await self._invoke_with_deadline(None, config, timeout)
        stable_uuid = str(config["configurable"]["thread_id"])
        return SavitarRunResult(run_uuid=stable_uuid, state=dict(result or {}))

    async def _invoke_with_deadline(self, graph_input, config, timeout_seconds: float):
        deadline = WorkflowDeadline.after(timeout_seconds)
        try:
            with use_workflow_deadline(deadline):
                async with asyncio.timeout(timeout_seconds):
                    return await self._graph.ainvoke(
                        graph_input, config=config, durability="sync"
                    )
        except TimeoutError as exc:
            raise SavitarWorkflowDeadlineExceeded(
                "The Agent Savitar workflow deadline expired"
            ) from exc
        except Exception as exc:
            if type(exc).__name__ == "GraphRecursionError":
                raise SavitarGraphRecursionLimitExceeded(
                    "Agent Savitar reached the maximum allowed graph steps."
                ) from exc
            raise

    def close(self) -> None:
        if not self._closed:
            self._checkpoint_resources.close()
            self._closed = True

    async def aclose(self) -> None:
        await asyncio.to_thread(self.close)

    def _ensure_open(self) -> None:
        if self._closed:
            raise SavitarRuntimeError("Agent Savitar runtime is closed")

    def __enter__(self) -> SavitarGraphRuntime:
        self._ensure_open()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    async def __aenter__(self) -> SavitarGraphRuntime:
        self._ensure_open()
        return self

    async def __aexit__(self, exc_type, exc, traceback) -> None:
        await self.aclose()


async def open_savitar_runtime(
    *,
    graph_builder: Callable[[object], CheckpointedGraph],
) -> SavitarGraphRuntime:
    """Open the saver off-loop, compile the graph and clean up on failure."""
    resources = await asyncio.to_thread(open_mysql_checkpointer)
    try:
        graph = graph_builder(resources.saver)
        return SavitarGraphRuntime(graph=graph, checkpoint_resources=resources)
    except Exception:
        await asyncio.to_thread(resources.close)
        raise
