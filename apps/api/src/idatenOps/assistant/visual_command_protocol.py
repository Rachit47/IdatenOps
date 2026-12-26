"""Allowlisted structured UI command protocol for Savitar Visual Command Centre.

Never accepts arbitrary HTML, JavaScript, SQL, shell commands, or external URLs.
The frontend validates these commands against its own approved routes and state.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from idatenops.infrastructure.errors import ValidationAppError


class UICommandName(StrEnum):
    OPEN_DASHBOARD = "OPEN_DASHBOARD"
    NAVIGATE_RECORD = "NAVIGATE_RECORD"
    SEARCH_LEADS = "SEARCH_LEADS"
    SEARCH_INVENTORY = "SEARCH_INVENTORY"
    APPLY_FILTER = "APPLY_FILTER"
    SELECT_RECORD = "SELECT_RECORD"
    HIGHLIGHT_FIELD = "HIGHLIGHT_FIELD"
    OPEN_TIMELINE = "OPEN_TIMELINE"
    SHOW_EVIDENCE = "SHOW_EVIDENCE"
    SHOW_RECOMMENDATION = "SHOW_RECOMMENDATION"
    SHOW_PROPOSAL = "SHOW_PROPOSAL"
    REQUEST_APPROVAL = "REQUEST_APPROVAL"
    REJECT_PROPOSAL = "REJECT_PROPOSAL"
    CANCEL_INTERACTION = "CANCEL_INTERACTION"
    REFRESH_VIEW = "REFRESH_VIEW"
    GET_BUSINESS_INSIGHTS = "GET_BUSINESS_INSIGHTS"


ALLOWED_DASHBOARDS: frozenset[str] = frozenset({
    "lead_recovery",
    "lead_review",
    "agent_trace",
    "agent_activity",
    "vehicle_inventory",
    "test_drive_schedule",
    "owner_command_centre",
    "reports",
})

ALLOWED_ENTITY_TYPES: frozenset[str] = frozenset({
    "lead",
    "prospect",
    "vehicle_listing",
    "test_drive_booking",
    "follow_up_task",
    "action_proposal",
    "policy_document",
    "agent_run",
})

_UNSAFE_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)<\s*script|javascript:|onerror\s*=|onload\s*="),
    re.compile(r"(?i)\b(drop\s+table|delete\s+from|insert\s+into|union\s+select|select\s+\*\s+from)\b"),
    re.compile(r"(?i)(https?://|file://|ftp://|\.\./|\.\.\\)"),
    re.compile(r"(?i)\b(subprocess|os\.system|eval\(|exec\()"),
)
_SAFE_FIELD_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def _check_safe_string(value: str, field_name: str) -> None:
    for pattern in _UNSAFE_VALUE_PATTERNS:
        if pattern.search(value):
            raise ValueError(f"Unsafe content rejected in parameter '{field_name}'.")


class StructuredUICommand(BaseModel):
    """Strict allowlisted UI instruction emitted by Savitar to the frontend."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    command: UICommandName
    dashboard: str | None = None
    entity_type: str | None = None
    entity_id: int | None = Field(default=None, gt=0)
    field_name: str | None = None
    filters: dict[str, str | int | float | bool] = Field(default_factory=dict)
    query_text: str | None = Field(default=None, max_length=200)
    requires_human_confirmation: bool = False

    @model_validator(mode="after")
    def validate_allowlists_and_safety(self):
        if self.dashboard is not None and self.dashboard not in ALLOWED_DASHBOARDS:
            raise ValueError(f"Dashboard '{self.dashboard}' is not in the allowlist.")
        if self.entity_type is not None and self.entity_type not in ALLOWED_ENTITY_TYPES:
            raise ValueError(f"Entity type '{self.entity_type}' is not in the allowlist.")
        if self.field_name is not None and not _SAFE_FIELD_NAME_RE.match(self.field_name):
            raise ValueError(f"Invalid field name '{self.field_name}'.")
        if self.query_text is not None:
            _check_safe_string(self.query_text, "query_text")
        for key, val in self.filters.items():
            if not _SAFE_FIELD_NAME_RE.match(key):
                raise ValueError(f"Invalid filter key '{key}'.")
            if isinstance(val, str):
                if len(val) > 120:
                    raise ValueError(f"Filter value for '{key}' exceeds 120 chars.")
                _check_safe_string(val, f"filters.{key}")

        # Enforce mandatory parameters for specific navigation/proposal actions
        if self.command is UICommandName.OPEN_DASHBOARD and not self.dashboard:
            raise ValueError("OPEN_DASHBOARD requires an allowlisted dashboard name.")
        if self.command in {UICommandName.NAVIGATE_RECORD, UICommandName.SELECT_RECORD, UICommandName.OPEN_TIMELINE}:
            if not self.entity_type or self.entity_id is None:
                raise ValueError(f"{self.command.value} requires entity_type and entity_id.")
        if self.command is UICommandName.HIGHLIGHT_FIELD and not self.field_name:
            raise ValueError("HIGHLIGHT_FIELD requires field_name.")
        if self.command in {UICommandName.REQUEST_APPROVAL, UICommandName.REJECT_PROPOSAL}:
            if self.entity_id is None:
                raise ValueError(f"{self.command.value} requires entity_id (proposal ID).")
        return self


def validate_ui_command(raw: dict[str, Any]) -> StructuredUICommand:
    """Validate untrusted/model-generated command payload strictly."""
    try:
        cmd = StructuredUICommand.model_validate(raw)
    except Exception as exc:
        raise ValidationAppError(
            "UI command rejected by allowlist validation.",
            error_code="invalid_ui_command",
            details=str(exc)[:200],
        ) from exc
    if cmd.command in {UICommandName.REQUEST_APPROVAL, UICommandName.REJECT_PROPOSAL}:
        return cmd.model_copy(update={"requires_human_confirmation": True})
    return cmd
