"""Provider-independent voice-first interaction contract (Indian English & Hinglish).

Speech recognition (STT), intent understanding (NLU), and speech synthesis (TTS)
are separate replaceable protocols. Voice NEVER proves user identity — every
request requires an authenticated TenantContext and preserves approval gates.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from idatenops.agent.guardrails import inspect_untrusted_text
from idatenops.assistant.visual_command_protocol import (
    StructuredUICommand,
    UICommandName,
    validate_ui_command,
)
from idatenops.tenancy.tenant_context import TenantContext


class VoiceInteractionState(StrEnum):
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    ACTING = "acting"
    SPEAKING = "speaking"
    CONFIRMATION = "confirmation"


class SpeechToTextProvider(Protocol):
    provider_name: str

    def transcribe(self, *, audio_bytes: bytes, language_hint: str) -> str: ...


class TextToSpeechProvider(Protocol):
    provider_name: str

    def synthesize(self, *, text: str, language_hint: str) -> bytes: ...


class VoiceCommandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transcript: str = Field(min_length=1, max_length=1000)
    corrected_transcript: str | None = Field(default=None, max_length=1000)
    language: str = Field(default="en-IN", pattern="^(en-IN|hi-IN|en-US|hinglish)$")
    conversation_id: str | None = Field(default=None, max_length=64)
    session_verified_by_token: bool = False  # Informational only; backend checks TenantContext!


class VoiceCommandResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: VoiceInteractionState
    effective_transcript: str
    recognized_intent: str
    structured_command: StructuredUICommand | None = None
    spoken_response_text: str
    evidence_references: tuple[str, ...] = ()
    approval_required: bool = False
    workflow_status: str
    blocked_reason: str | None = None


_SUV_PATTERN = re.compile(r"\b(suv|suvs)\b", re.IGNORECASE)
_NO_TEST_DRIVE_PATTERN = re.compile(
    r"(haven'?t booked|no test drive|without test drive|test drive book nahi|test drive nahi)",
    re.IGNORECASE,
)


def interpret_voice_transcript(text: str) -> tuple[str, StructuredUICommand | None, str, bool]:
    """Deterministic baseline NLU supporting Indian English and Hinglish commands."""
    norm = re.sub(r"\s+", " ", text).strip().lower()

    if any(p in norm for p in ("run my dealership", "dealership chalao", "aaj ka summary", "daily briefing")):
        cmd = validate_ui_command({"command": UICommandName.GET_BUSINESS_INSIGHTS.value, "dashboard": "owner_command_centre"})
        return (
            "daily_dealership_briefing",
            cmd,
            "Opening the Owner Command Centre and preparing today's dealership briefing.",
            False,
        )

    if any(p in norm for p in ("cancel", "band karo", "rok do", "rehne do")):
        cmd = validate_ui_command({"command": UICommandName.CANCEL_INTERACTION.value})
        return ("cancel_interaction", cmd, "Okay, cancelling the current interaction.", False)

    if any(p in norm for p in ("reject proposal", "proposal reject", "mana karo")):
        match = re.search(r"\b(\d+)\b", norm)
        if match:
            cmd = validate_ui_command({"command": UICommandName.REJECT_PROPOSAL.value, "entity_type": "action_proposal", "entity_id": int(match.group(1))})
            return ("reject_proposal", cmd, f"Please confirm rejection of proposal {match.group(1)}.", True)

    if any(p in norm for p in ("approve proposal", "proposal approve", "approve karo")):
        match = re.search(r"\b(\d+)\b", norm)
        if match:
            cmd = validate_ui_command({"command": UICommandName.REQUEST_APPROVAL.value, "entity_type": "action_proposal", "entity_id": int(match.group(1))})
            return (
                "request_approval",
                cmd,
                f"Voice cannot auto-approve proposal {match.group(1)}. Please confirm explicitly in the approval dialog.",
                True,
            )

    if _SUV_PATTERN.search(norm) and _NO_TEST_DRIVE_PATTERN.search(norm):
        cmd = validate_ui_command({
            "command": UICommandName.SEARCH_LEADS.value,
            "dashboard": "lead_recovery",
            "filters": {"preferred_body_type": "SUV", "has_test_drive": False},
        })
        return (
            "search_leads_suv_without_test_drive",
            cmd,
            "Searching active leads interested in SUVs with no test drive booked yet.",
            False,
        )

    if any(p in norm for p in ("overdue lead", "missed lead", "pending follow", "overdue dikhao")):
        cmd = validate_ui_command({
            "command": UICommandName.SEARCH_LEADS.value,
            "dashboard": "lead_recovery",
            "filters": {"overdue_only": True},
        })
        return ("search_overdue_leads", cmd, "Opening overdue leads in Lead Recovery.", False)

    if any(p in norm for p in ("inventory", "stock", "gaadi", "cars available", "car dikhao")):
        filters: dict[str, str | int | float | bool] = {}
        if _SUV_PATTERN.search(norm):
            filters["body_type"] = "SUV"
        cmd = validate_ui_command({
            "command": UICommandName.SEARCH_INVENTORY.value,
            "dashboard": "vehicle_inventory",
            "filters": filters,
        })
        return ("search_inventory", cmd, "Opening Vehicle Inventory with your filters.", False)

    if any(p in norm for p in ("report", "insights", "analytics", "performance")):
        cmd = validate_ui_command({"command": UICommandName.GET_BUSINESS_INSIGHTS.value, "dashboard": "reports"})
        return ("get_business_insights", cmd, "Opening deterministic business reports.", False)

    return (
        "clarification_required",
        None,
        "I am not sure which action you want. Could you clarify whether you want to search leads, check inventory, or view reports?",
        False,
    )


class VoiceInteractionService:
    """Process transcribed voice commands strictly inside a verified TenantContext."""

    def process_command(
        self,
        ctx: TenantContext,
        req: VoiceCommandRequest,
    ) -> VoiceCommandResponse:
        # ctx is ALWAYS derived from verified JWT/session — voice never authenticates.
        effective_text = (req.corrected_transcript or req.transcript).strip()
        inspection = inspect_untrusted_text(effective_text, max_chars=1000)
        if not inspection.allowed:
            return VoiceCommandResponse(
                state=VoiceInteractionState.SPEAKING,
                effective_transcript="[REDACTED_UNSAFE_INPUT]",
                recognized_intent="blocked_unsafe_input",
                structured_command=None,
                spoken_response_text="I cannot execute that command safely. Please rephrase or use the standard workspace.",
                approval_required=False,
                workflow_status="blocked",
                blocked_reason=inspection.reason_code,
            )

        intent, cmd, spoken, approval_required = interpret_voice_transcript(effective_text)
        state = (
            VoiceInteractionState.CONFIRMATION
            if approval_required
            else VoiceInteractionState.ACTING
            if cmd is not None
            else VoiceInteractionState.SPEAKING
        )
        return VoiceCommandResponse(
            state=state,
            effective_transcript=effective_text,
            recognized_intent=intent,
            structured_command=cmd,
            spoken_response_text=spoken,
            evidence_references=(f"tenant:{ctx.tenant_id}", f"actor:{ctx.actor.user_id}"),
            approval_required=approval_required,
            workflow_status="awaiting_confirmation" if approval_required else ("ready" if cmd else "needs_clarification"),
        )
