"""Persist safe, ordered Agent Savitar execution traces in MySQL.

This module writes only to the existing agent_runs and agent_run_events tables.
It does not store prompts, raw buyer notes, hidden model reasoning, secrets,
or complete tool payloads.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Mapping
from contextlib import contextmanager
from enum import StrEnum
from typing import Any, ContextManager
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


class TraceRunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"


class TraceRunType(StrEnum):
    DAILY_LEAD_RECOVERY = "daily_lead_recovery"
    SINGLE_LEAD_INVESTIGATION = "single_lead_investigation"
    EVALUATION = "evaluation"


class TraceEventType(StrEnum):
    STATE_TRANSITION = "state_transition"
    MODEL_CALL = "model_call"
    TOOL_CALL = "tool_call"
    RETRIEVAL = "retrieval"
    GUARDRAIL = "guardrail"
    PROPOSAL = "proposal"
    ACTION_EXECUTION = "action_execution"
    ERROR = "error"
    EVALUATION = "evaluation"


class TraceEventStatus(StrEnum):
    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class TracePersistenceError(RuntimeError):
    """Raised when a trace record cannot be stored safely."""


SessionScopeFactory = Callable[[], ContextManager[Session]]

# Only these short, structured fields may enter JSON trace summaries.
# Raw notes, prompts, model responses, credentials, and arbitrary text are excluded.
_SAFE_SUMMARY_KEYS = {
    "lead_id",
    "activity_count",
    "activity_ids",
    "tool_name",
    "result_count",
    "intent",
    "supporting_activity_ids",
    "route",
    "status",
    "error_code",
    "model_provider",
    "model_name",
    "candidate_count",
    "proposal_count",
}
_INTEGER_SUMMARY_KEYS = {
    "lead_id",
    "activity_count",
    "result_count",
    "candidate_count",
    "proposal_count",
}
_ID_LIST_SUMMARY_KEYS = {"activity_ids", "supporting_activity_ids"}
_ENUM_SUMMARY_VALUES = {
    "intent": {"test_drive", "follow_up", "human_review"},
    "route": {"test_drive", "follow_up", "human_review"},
    "status": {"investigating", "completed", "failed", "running", "succeeded", "partial"},
}
_STRING_SUMMARY_PATTERNS = {
    "tool_name": re.compile(r"^[a-z][a-z0-9_]{0,79}$"),
    "error_code": re.compile(r"^[a-z][a-z0-9_]{0,79}$"),
    "model_provider": re.compile(r"^[a-z][a-z0-9_-]{0,79}$"),
    "model_name": re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+\-]{0,119}$"),
}
_SAFE_ERROR_SUMMARIES = {
    "invalid_lead_id": "The lead ID did not pass validation.",
    "unknown_tool": "The requested tool is not approved.",
    "invalid_arguments": "The tool arguments did not pass validation.",
    "tool_execution_failed": "The lead activity tool did not complete.",
    "activity_history_retrieval_failed": "Activity history could not be retrieved.",
    "intent_classification_failed": "Activity intent classification failed.",
    "llm_provider_error": "The configured model provider failed.",
    "mcp_tool_execution_failed": "The MCP tool did not complete.",
    "approved_tool_unavailable": "The approved MCP tool is unavailable.",
    "invalid_tool_response": "The MCP tool returned an invalid response.",
    "mcp_connection_failed": "The MCP server connection failed.",
}
_MAX_SUMMARY_ITEMS = 100
_MAX_SUMMARY_STRING_LENGTH = 120


def _safe_error_details(
    error_code: str | None,
    error_summary: str | None,
) -> tuple[str | None, str | None]:
    """Store known error codes and fixed messages, never raw exception text."""

    if error_code is not None and not re.fullmatch(r"[a-z][a-z0-9_]{0,79}", error_code):
        raise ValueError("error_code has an invalid format")
    if error_summary is None:
        return error_code, None
    if error_code is None:
        return None, "The operation failed."
    return error_code, _SAFE_ERROR_SUMMARIES.get(
        error_code,
        "The operation failed.",
    )


def _clean_summary(summary: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Keep only approved, typed, small JSON-safe summary fields."""

    if summary is None:
        return None
    if not isinstance(summary, Mapping):
        raise ValueError("Trace summary must be a mapping")

    cleaned: dict[str, Any] = {}
    for key, value in summary.items():
        if key not in _SAFE_SUMMARY_KEYS or value is None:
            continue

        if key in _INTEGER_SUMMARY_KEYS:
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"Trace summary field {key} must be a non-negative integer")
            if key == "lead_id" and value == 0:
                raise ValueError("Trace summary lead_id must be positive")
            cleaned[key] = value
            continue

        if key in _ID_LIST_SUMMARY_KEYS:
            if not isinstance(value, (list, tuple)) or len(value) > _MAX_SUMMARY_ITEMS:
                raise ValueError(f"Trace summary field {key} must be a short ID list")
            if not all(
                isinstance(item, int) and not isinstance(item, bool) and item > 0
                for item in value
            ):
                raise ValueError(f"Trace summary field {key} must contain positive integer IDs")
            cleaned[key] = list(value)
            continue

        if key in _ENUM_SUMMARY_VALUES:
            if not isinstance(value, str) or value not in _ENUM_SUMMARY_VALUES[key]:
                raise ValueError(f"Trace summary field {key} has an unsupported value")
            cleaned[key] = value
            continue

        pattern = _STRING_SUMMARY_PATTERNS.get(key)
        if pattern is not None:
            if not isinstance(value, str) or not pattern.fullmatch(value):
                raise ValueError(f"Trace summary field {key} has an invalid format")
            cleaned[key] = value[:_MAX_SUMMARY_STRING_LENGTH]

    return cleaned


def _json_summary(summary: Mapping[str, Any] | None) -> str | None:
    cleaned = _clean_summary(summary)
    if cleaned is None:
        return None
    return json.dumps(cleaned, separators=(",", ":"), ensure_ascii=True)


def _database_session_scope() -> ContextManager[Session]:
    """Adapt the existing generator-based DB dependency to a context manager."""

    from idatenops.infrastructure.database import get_db_session

    return contextmanager(get_db_session)()


class SQLAlchemyTraceRecorder:
    """Write trace records using short, independent SQLAlchemy transactions.

    A fresh DB session is opened for each write. This keeps trace commits
    separate from the workflow's read session and preserves events when a
    later model or tool step fails.
    """

    def __init__(
        self,
        session_scope_factory: SessionScopeFactory | None = None,
    ) -> None:
        self._session_scope_factory = (
            session_scope_factory or _database_session_scope
        )

    def start_run(
        self,
        *,
        run_uuid: str,
        run_type: str,
        initiated_by: str = "local_operator",
        model_provider: str | None = None,
        model_name: str | None = None,
        tenant_id: int | None = None,
        initiated_by_user_id: int | None = None,
    ) -> int:
        """Insert a running agent_runs row and return its database ID."""

        try:
            UUID(run_uuid)
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError("run_uuid must be a valid UUID string") from exc
        if run_type not in {item.value for item in TraceRunType}:
            raise ValueError("run_type is not supported by the project schema")
        if tenant_id is not None and (isinstance(tenant_id, bool) or tenant_id <= 0):
            raise ValueError("tenant_id must be a positive integer when provided")

        find_existing = text(
            "SELECT agent_run_id, run_type, tenant_id FROM agent_runs "
            "WHERE run_uuid = :run_uuid FOR UPDATE"
        )
        statement = text(
            """
            INSERT INTO agent_runs (
                tenant_id, run_uuid, run_type, run_status, initiated_by,
                initiated_by_user_id, model_provider, model_name, started_at
            ) VALUES (
                :tenant_id, :run_uuid, :run_type, :run_status, :initiated_by,
                :initiated_by_user_id, :model_provider, :model_name, UTC_TIMESTAMP(3)
            )
            """
        )
        parameters = {
            "tenant_id": tenant_id,
            "run_uuid": run_uuid,
            "run_type": run_type,
            "run_status": TraceRunStatus.RUNNING.value,
            "initiated_by": initiated_by[:100],
            "initiated_by_user_id": initiated_by_user_id,
            "model_provider": model_provider[:80] if model_provider else None,
            "model_name": model_name[:120] if model_name else None,
        }
        try:
            with self._session_scope_factory() as session:
                with session.begin():
                    existing = session.execute(
                        find_existing, {"run_uuid": run_uuid}
                    ).mappings().first()
                    if existing is not None:
                        if existing["run_type"] != run_type:
                            raise TracePersistenceError(
                                "Run UUID is already used by another run type"
                            )
                        if (
                            existing.get("tenant_id") is not None
                            and tenant_id is not None
                            and int(existing["tenant_id"]) != tenant_id
                        ):
                            raise TracePersistenceError(
                                "Run UUID belongs to another tenant"
                            )
                        if (
                            existing.get("tenant_id") is not None
                            and tenant_id is None
                        ):
                            raise TracePersistenceError(
                                "Run UUID belongs to another tenant"
                            )
                        return int(existing["agent_run_id"])
                    result = session.execute(statement, parameters)
                    run_id = result.lastrowid
                    if not isinstance(run_id, int) or run_id <= 0:
                        raise TracePersistenceError(
                            "Database did not return an agent run ID"
                        )
                    return run_id
        except IntegrityError as exc:
            # Another process may have inserted this run UUID after our read.
            try:
                with self._session_scope_factory() as session:
                    existing = session.execute(
                        text("SELECT agent_run_id, run_type, tenant_id FROM agent_runs WHERE run_uuid = :run_uuid"),
                        {"run_uuid": run_uuid},
                    ).mappings().first()
                if (
                    existing is not None
                    and existing["run_type"] == run_type
                    and (
                        existing.get("tenant_id") is None
                        or (tenant_id is not None and int(existing["tenant_id"]) == tenant_id)
                    )
                ):
                    return int(existing["agent_run_id"])
            except Exception:
                pass
            raise TracePersistenceError("Could not start agent trace") from exc
        except Exception as exc:
            if isinstance(exc, TracePersistenceError):
                raise
            raise TracePersistenceError("Could not start agent trace") from exc

    def record_event(
        self,
        *,
        run_id: int,
        event_type: TraceEventType,
        component_name: str,
        event_status: TraceEventStatus,
        input_summary: Mapping[str, Any] | None = None,
        output_summary: Mapping[str, Any] | None = None,
        duration_ms: int | None = None,
        error_code: str | None = None,
        error_summary: str | None = None,
    ) -> int:
        """Append the next event sequence while locking its parent run row."""

        if isinstance(run_id, bool) or not isinstance(run_id, int) or run_id <= 0:
            raise ValueError("run_id must be a positive integer")
        if not component_name or len(component_name) > 120:
            raise ValueError("component_name must contain 1 to 120 characters")
        if duration_ms is not None and duration_ms < 0:
            raise ValueError("duration_ms cannot be negative")

        input_json = _json_summary(input_summary)
        output_json = _json_summary(output_summary)
        safe_error_code, safe_error_summary = _safe_error_details(
            error_code,
            error_summary,
        )

        lock_run = text(
            "SELECT agent_run_id, run_status FROM agent_runs "
            "WHERE agent_run_id = :run_id FOR UPDATE"
        )
        next_sequence = text(
            "SELECT COALESCE(MAX(event_sequence), 0) + 1 "
            "FROM agent_run_events WHERE agent_run_id = :run_id"
        )
        insert_event = text(
            """
            INSERT INTO agent_run_events (
                agent_run_id, event_sequence, event_type, component_name,
                event_status, input_summary, output_summary, duration_ms,
                error_code, error_summary
            ) VALUES (
                :run_id, :event_sequence, :event_type, :component_name,
                :event_status, :input_summary, :output_summary, :duration_ms,
                :error_code, :error_summary
            )
            """
        )

        try:
            with self._session_scope_factory() as session:
                with session.begin():
                    locked_run = session.execute(
                        lock_run, {"run_id": run_id}
                    ).mappings().first()
                    if locked_run is None:
                        raise TracePersistenceError("Agent run does not exist")
                    if locked_run.get("run_status") not in (None, TraceRunStatus.RUNNING.value):
                        raise TracePersistenceError("Cannot append events to a completed agent run")

                    sequence = session.execute(
                        next_sequence, {"run_id": run_id}
                    ).scalar_one()
                    session.execute(
                        insert_event,
                        {
                            "run_id": run_id,
                            "event_sequence": sequence,
                            "event_type": event_type.value,
                            "component_name": component_name,
                            "event_status": event_status.value,
                            "input_summary": input_json,
                            "output_summary": output_json,
                            "duration_ms": duration_ms,
                            "error_code": safe_error_code,
                            "error_summary": safe_error_summary,
                        },
                    )
                    return int(sequence)
        except Exception as exc:
            if isinstance(exc, TracePersistenceError):
                raise
            raise TracePersistenceError("Could not append agent trace event") from exc

    def finish_run(
        self,
        *,
        run_id: int,
        run_status: TraceRunStatus,
        duration_ms: int,
        result_summary: Mapping[str, Any] | None = None,
        error_code: str | None = None,
        error_summary: str | None = None,
    ) -> None:
        """Set the final run status and store a safe summary."""

        if isinstance(run_id, bool) or not isinstance(run_id, int) or run_id <= 0:
            raise ValueError("run_id must be a positive integer")
        if duration_ms < 0:
            raise ValueError("duration_ms cannot be negative")

        statement = text(
            """
            UPDATE agent_runs
            SET run_status = :run_status,
                duration_ms = :duration_ms,
                result_summary = :result_summary,
                error_code = :error_code,
                error_summary = :error_summary,
                completed_at = UTC_TIMESTAMP(3)
            WHERE agent_run_id = :run_id
              AND run_status = 'running'
            """
        )
        try:
            with self._session_scope_factory() as session:
                with session.begin():
                    result = session.execute(
                        statement,
                        {
                            "run_id": run_id,
                            "run_status": run_status.value,
                            "duration_ms": duration_ms,
                            "result_summary": _json_summary(result_summary),
                            "error_code": _safe_error_details(
                                error_code, error_summary
                            )[0],
                            "error_summary": _safe_error_details(
                                error_code, error_summary
                            )[1],
                        },
                    )
                    if result.rowcount == 0:
                        raise TracePersistenceError("Agent run does not exist")
        except Exception as exc:
            if isinstance(exc, TracePersistenceError):
                raise
            raise TracePersistenceError("Could not finish agent trace") from exc


def build_default_trace_recorder() -> SQLAlchemyTraceRecorder:
    """Build the production recorder without opening a DB connection yet."""

    return SQLAlchemyTraceRecorder()
