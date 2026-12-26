"""14-event Server-Sent Events (SSE) progress stream for live Savitar transparency.

Never exposes hidden chain-of-thought, raw prompts, secrets, or premature success.
"""

from __future__ import annotations

import json
from collections import deque
from datetime import datetime, timezone
from enum import StrEnum
from threading import Lock
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from idatenops.infrastructure.errors import ValidationAppError
from idatenops.infrastructure.logging import sanitize_log_value


class AssistantStreamEventType(StrEnum):
    RUN_STARTED = "run_started"
    INTENT_IDENTIFIED = "intent_identified"
    PLAN_CREATED = "plan_created"
    STEP_STARTED = "step_started"
    TOOL_STARTED = "tool_started"
    TOOL_COMPLETED = "tool_completed"
    EVIDENCE_FOUND = "evidence_found"
    DECISION_READY = "decision_ready"
    NAVIGATION_REQUESTED = "navigation_requested"
    PROPOSAL_CREATED = "proposal_created"
    APPROVAL_REQUIRED = "approval_required"
    ACTION_EXECUTED = "action_executed"
    RUN_COMPLETED = "run_completed"
    RUN_FAILED = "run_failed"


_FORBIDDEN_PAYLOAD_KEYS = frozenset({
    "chain_of_thought",
    "hidden_reasoning",
    "raw_prompt",
    "system_prompt",
    "password",
    "secret",
    "api_key",
    "access_token",
    "refresh_token",
})


class AssistantStreamEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    run_uuid: str = Field(min_length=8, max_length=64)
    sequence: int = Field(ge=1)
    event_type: AssistantStreamEventType
    summary: str = Field(min_length=1, max_length=300)
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp_utc: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def _sanitize_event_data(data: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in data.items():
        if str(key).lower() in _FORBIDDEN_PAYLOAD_KEYS:
            raise ValidationAppError(
                f"Field '{key}' is prohibited in assistant SSE events.",
                error_code="unsafe_sse_field",
            )
        cleaned[str(key)] = sanitize_log_value(str(key), value)
    return cleaned


def format_sse_frame(event: AssistantStreamEvent) -> str:
    """Serialize one event into standard text/event-stream wire format."""
    payload = event.model_dump(mode="json")
    return (
        f"id: {event.sequence}\n"
        f"event: {event.event_type.value}\n"
        f"data: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n"
    )


class AssistantEventBus:
    """Bounded in-memory per-tenant/per-run SSE event buffer."""

    def __init__(self, *, max_events_per_run: int = 200) -> None:
        self._lock = Lock()
        self._max = max(10, max_events_per_run)
        self._runs: dict[tuple[int, str], deque[AssistantStreamEvent]] = {}
        self._seq: dict[tuple[int, str], int] = {}

    def emit(
        self,
        *,
        tenant_id: int,
        run_uuid: str,
        event_type: AssistantStreamEventType,
        summary: str,
        data: dict[str, Any] | None = None,
        backend_confirmed: bool = False,
    ) -> AssistantStreamEvent:
        """Emit a sanitized progress event; blocks unconfirmed action_executed."""
        if event_type is AssistantStreamEventType.ACTION_EXECUTED and not backend_confirmed:
            raise ValidationAppError(
                "action_executed cannot be emitted before backend transaction confirmation.",
                error_code="premature_success_event_blocked",
            )
        safe_data = _sanitize_event_data(data or {})
        key = (tenant_id, run_uuid)
        with self._lock:
            seq = self._seq.get(key, 0) + 1
            self._seq[key] = seq
            buf = self._runs.setdefault(key, deque(maxlen=self._max))
            event = AssistantStreamEvent(
                run_uuid=run_uuid,
                sequence=seq,
                event_type=event_type,
                summary=summary.strip()[:300],
                data=safe_data,
            )
            buf.append(event)
            return event

    def get_events(
        self,
        *,
        tenant_id: int,
        run_uuid: str,
        since_sequence: int = 0,
    ) -> list[AssistantStreamEvent]:
        """Return events strictly scoped to the verified tenant_id and run_uuid."""
        with self._lock:
            buf = self._runs.get((tenant_id, run_uuid), ())
            return [e for e in buf if e.sequence > since_sequence]

    def format_sse_stream(
        self,
        *,
        tenant_id: int,
        run_uuid: str,
        since_sequence: int = 0,
    ) -> list[str]:
        return [
            format_sse_frame(e)
            for e in self.get_events(
                tenant_id=tenant_id, run_uuid=run_uuid, since_sequence=since_sequence
            )
        ]
