"""Models for Owner Command Centre dashboard, explainability, and workflow controls."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from idatenops.agent.autonomy_policy import (
    AutonomyLevel,
    WorkflowControlState,
)
from idatenops.reports.business_reports_models import BusinessReportsSnapshot


class OperationalAlertView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: str = Field(pattern="^(info|warning|critical)$")
    alert_code: str
    message: str
    count: int = Field(ge=0)


class WorkflowControlUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    autonomy_level: AutonomyLevel
    control_state: WorkflowControlState
    reason_note: str | None = Field(default=None, max_length=300)


class WorkflowControlStatusView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_code: str
    title: str
    autonomy_level: AutonomyLevel
    control_state: WorkflowControlState
    non_overridable_restricted: bool = False
    reason_note: str | None = None


class SavitarExplanationView(BaseModel):
    """Owner-facing explanation of why Savitar recommended or executed an action.

    Shows verifiable facts, rules, evidence citations, and outcome — NEVER hidden chain-of-thought.
    """

    model_config = ConfigDict(extra="forbid")

    proposal_id: int
    action_type: str
    proposal_status: str
    decided_by: str | None = None
    evidence_refs: list[Any] = Field(default_factory=list)
    policy_citations: list[Any] = Field(default_factory=list)
    rules_checked: tuple[str, ...] = ()
    outcome_summary: str


class OwnerDashboardSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: int
    reports: BusinessReportsSnapshot
    alerts: list[OperationalAlertView] = Field(default_factory=list)
    failed_workflows_count: int = Field(ge=0)
    ai_runs_count: int = Field(ge=0)
    automation_controls: list[WorkflowControlStatusView] = Field(default_factory=list)
    telemetry: dict[str, Any] = Field(default_factory=dict)
