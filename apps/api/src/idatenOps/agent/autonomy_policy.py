"""3-level configurable autonomy policy, kill switches, and Decision Envelope.

No user or AI agent may disable mandatory platform security controls.
"""

from __future__ import annotations

from enum import IntEnum, StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AutonomyLevel(IntEnum):
    LEVEL_1_AUTONOMOUS = 1
    LEVEL_2_APPROVAL_REQUIRED = 2
    LEVEL_3_RESTRICTED = 3


class WorkflowControlState(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    RESTRICTED = "restricted"


# Hard platform floor: these capabilities can NEVER be set to autonomous execution.
NON_OVERRIDABLE_RESTRICTIONS: frozenset[str] = frozenset({
    "proposals.self_approve",
    "sql.execute_arbitrary",
    "shell.execute",
    "comms.override_dnc",
    "pricing.commit_discount",
    "finance.approve_loan",
    "auth.disable_security",
    "bookings.auto_no_show",
    "bookings.auto_release_checkout",
})


class WorkflowControlPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    workflow_code: str = Field(min_length=2, max_length=64)
    autonomy_level: AutonomyLevel = AutonomyLevel.LEVEL_2_APPROVAL_REQUIRED
    control_state: WorkflowControlState = WorkflowControlState.ACTIVE
    reason_note: str | None = Field(default=None, max_length=300)


class AutonomyEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    allowed_to_run: bool
    effective_autonomy_level: AutonomyLevel
    requires_human_approval: bool
    reason_code: str


class RecommendationSummary(BaseModel):
    """Required structured explanation for every important Savitar recommendation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    finding: str = Field(min_length=1, max_length=500)
    evidence_refs: tuple[str, ...] = ()
    why_it_matters: str = Field(min_length=1, max_length=400)
    recommended_next_step: str = Field(min_length=1, max_length=400)
    risks_or_missing_info: tuple[str, ...] = ()
    approval_required: bool = True


class DecisionEnvelope(BaseModel):
    """Explicit separation of facts, backend rules, AI interpretations, recs, and actions."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    facts: dict[str, Any] = Field(default_factory=dict)
    rules_applied: tuple[str, ...] = ()
    interpretations: tuple[str, ...] = ()
    recommendation: RecommendationSummary | None = None
    executed_actions: tuple[str, ...] = ()


def evaluate_autonomy(
    *,
    capability_name: str,
    default_level: AutonomyLevel,
    control: WorkflowControlPolicy | None = None,
) -> AutonomyEvaluation:
    """Resolve effective execution permissions while enforcing platform safety floors."""
    if capability_name in NON_OVERRIDABLE_RESTRICTIONS:
        return AutonomyEvaluation(
            allowed_to_run=False,
            effective_autonomy_level=AutonomyLevel.LEVEL_3_RESTRICTED,
            requires_human_approval=True,
            reason_code="platform_non_overridable_restriction",
        )

    if control is not None:
        if control.control_state is WorkflowControlState.PAUSED:
            return AutonomyEvaluation(
                allowed_to_run=False,
                effective_autonomy_level=control.autonomy_level,
                requires_human_approval=True,
                reason_code="workflow_paused_by_owner",
            )
        if control.control_state is WorkflowControlState.RESTRICTED:
            return AutonomyEvaluation(
                allowed_to_run=False,
                effective_autonomy_level=AutonomyLevel.LEVEL_3_RESTRICTED,
                requires_human_approval=True,
                reason_code="workflow_restricted_by_owner",
            )
        effective = AutonomyLevel(max(int(default_level), int(control.autonomy_level)))
    else:
        effective = default_level

    if effective is AutonomyLevel.LEVEL_3_RESTRICTED:
        return AutonomyEvaluation(
            allowed_to_run=False,
            effective_autonomy_level=effective,
            requires_human_approval=True,
            reason_code="restricted_requires_separate_human_process",
        )
    if effective is AutonomyLevel.LEVEL_2_APPROVAL_REQUIRED:
        return AutonomyEvaluation(
            allowed_to_run=True,
            effective_autonomy_level=effective,
            requires_human_approval=True,
            reason_code="human_approval_required",
        )
    return AutonomyEvaluation(
        allowed_to_run=True,
        effective_autonomy_level=effective,
        requires_human_approval=False,
        reason_code="autonomous_low_risk_allowed",
    )
