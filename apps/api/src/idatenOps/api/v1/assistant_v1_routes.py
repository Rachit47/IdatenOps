"""Versioned /api/v1 endpoints for Savitar visual commands, voice, and 14-event SSE."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import StreamingResponse

from idatenops.assistant.assistant_event_stream import AssistantEventBus
from idatenops.assistant.visual_command_protocol import (
    StructuredUICommand,
    validate_ui_command,
)
from idatenops.assistant.voice_interaction_service import (
    VoiceCommandRequest,
    VoiceCommandResponse,
    VoiceInteractionService,
)
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.tenancy.tenant_dependencies import require_permission

router = APIRouter(prefix="/api/v1/assistant", tags=["Assistant (v1)"])
_voice_service = VoiceInteractionService()


def get_event_bus(request: Request) -> AssistantEventBus:
    bus = getattr(request.app.state, "assistant_event_bus", None)
    if bus is None:
        bus = AssistantEventBus()
        request.app.state.assistant_event_bus = bus
    return bus


@router.post(
    "/commands/validate",
    response_model=StructuredUICommand,
    summary="Validate a structured UI command against the fixed allowlist",
)
def validate_assistant_command(
    payload: dict[str, Any],
    ctx: Annotated[TenantContext, Depends(require_permission("ai.invoke"))],
) -> StructuredUICommand:
    del ctx  # Verified auth + tenant + ai.invoke permission enforced.
    return validate_ui_command(payload)


@router.post(
    "/voice-command",
    response_model=VoiceCommandResponse,
    summary="Process a transcribed voice command inside a verified session",
)
def handle_voice_command(
    body: VoiceCommandRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("ai.invoke"))],
) -> VoiceCommandResponse:
    return _voice_service.process_command(ctx, body)


@router.get(
    "/runs/{run_uuid}/events",
    summary="Stream tenant-scoped SSE progress events for an assistant run",
)
def stream_run_events(
    run_uuid: Annotated[str, Path(min_length=8, max_length=64)],
    ctx: Annotated[TenantContext, Depends(require_permission("ai.invoke"))],
    bus: Annotated[AssistantEventBus, Depends(get_event_bus)],
    since_sequence: Annotated[int, Query(ge=0)] = 0,
) -> StreamingResponse:
    frames = bus.format_sse_stream(
        tenant_id=ctx.tenant_id,
        run_uuid=run_uuid,
        since_sequence=since_sequence,
    )

    def _iter():
        yield from frames

    return StreamingResponse(
        _iter(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
