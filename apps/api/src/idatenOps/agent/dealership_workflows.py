"""Controlled catalogue of the 13 AI-operated dealership workflows + daily briefing.

Uses bounded deterministic steps, respects owner pause/resume/restrict kill switches,
and outputs structured DecisionEnvelopes separating facts, rules, recommendations,
and actually executed actions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from idatenops.agent.autonomy_policy import (
    AutonomyLevel,
    DecisionEnvelope,
    RecommendationSummary,
    WorkflowControlPolicy,
    evaluate_autonomy,
)
from idatenops.audit.audit_service import AuditService
from idatenops.tenancy.tenant_context import TenantContext


@dataclass(frozen=True, slots=True)
class DealershipWorkflowSpec:
    workflow_code: str
    title: str
    default_autonomy_level: AutonomyLevel
    max_steps: int
    capability_name: str


# The 13 approved AI-operated dealership workflows.
DEALERSHIP_WORKFLOW_CATALOGUE: dict[str, DealershipWorkflowSpec] = {
    "lead_intake_classification": DealershipWorkflowSpec(
        "lead_intake_classification", "Lead intake and classification",
        AutonomyLevel.LEVEL_1_AUTONOMOUS, 3, "leads.classify",
    ),
    "lead_prioritization": DealershipWorkflowSpec(
        "lead_prioritization", "Lead prioritization",
        AutonomyLevel.LEVEL_1_AUTONOMOUS, 3, "leads.prioritize",
    ),
    "lead_recovery": DealershipWorkflowSpec(
        "lead_recovery", "Overdue lead recovery",
        AutonomyLevel.LEVEL_2_APPROVAL_REQUIRED, 6, "leads.recover",
    ),
    "customer_assistance": DealershipWorkflowSpec(
        "customer_assistance", "Customer assistance",
        AutonomyLevel.LEVEL_1_AUTONOMOUS, 4, "customer.assist",
    ),
    "vehicle_matching": DealershipWorkflowSpec(
        "vehicle_matching", "Vehicle matching and alternatives",
        AutonomyLevel.LEVEL_1_AUTONOMOUS, 3, "inventory.match",
    ),
    "test_drive_coordination": DealershipWorkflowSpec(
        "test_drive_coordination", "Test-drive coordination",
        AutonomyLevel.LEVEL_2_APPROVAL_REQUIRED, 5, "bookings.propose",
    ),
    "inventory_monitoring": DealershipWorkflowSpec(
        "inventory_monitoring", "Inventory ageing and readiness monitoring",
        AutonomyLevel.LEVEL_1_AUTONOMOUS, 3, "inventory.monitor",
    ),
    "internal_task_management": DealershipWorkflowSpec(
        "internal_task_management", "Internal follow-up task management",
        AutonomyLevel.LEVEL_2_APPROVAL_REQUIRED, 4, "tasks.propose",
    ),
    "appointment_reminders": DealershipWorkflowSpec(
        "appointment_reminders", "Appointment reminders",
        AutonomyLevel.LEVEL_1_AUTONOMOUS, 3, "comms.send_reminder",
    ),
    "customer_communication": DealershipWorkflowSpec(
        "customer_communication", "Controlled customer communication",
        AutonomyLevel.LEVEL_2_APPROVAL_REQUIRED, 4, "comms.dispatch",
    ),
    "business_reporting": DealershipWorkflowSpec(
        "business_reporting", "Deterministic business reporting",
        AutonomyLevel.LEVEL_1_AUTONOMOUS, 3, "reports.generate",
    ),
    "exception_detection": DealershipWorkflowSpec(
        "exception_detection", "Operational exception detection",
        AutonomyLevel.LEVEL_1_AUTONOMOUS, 3, "operations.detect_exceptions",
    ),
    "workflow_escalation": DealershipWorkflowSpec(
        "workflow_escalation", "Human escalation routing",
        AutonomyLevel.LEVEL_1_AUTONOMOUS, 2, "operations.escalate",
    ),
}


class DailyDealershipBriefing(BaseModel):
    """Structured result for 'Savitar, run my dealership today'."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: int
    executed_workflows: list[str] = Field(default_factory=list)
    paused_or_restricted: list[str] = Field(default_factory=list)
    awaiting_approval: list[str] = Field(default_factory=list)
    decision: DecisionEnvelope


class DealershipWorkflowCoordinator:
    """Runs approved bounded dealership workflows with autonomy and kill-switch checks."""

    def __init__(
        self,
        *,
        controls_by_workflow: dict[str, WorkflowControlPolicy] | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._controls = dict(controls_by_workflow or {})
        self._audit = audit_service

    def set_control(self, control: WorkflowControlPolicy) -> None:
        self._controls[control.workflow_code] = control

    def evaluate_workflow(self, workflow_code: str):
        spec = DEALERSHIP_WORKFLOW_CATALOGUE.get(workflow_code)
        if spec is None:
            raise ValueError(f"Unknown workflow code: {workflow_code}")
        control = self._controls.get(workflow_code)
        return spec, evaluate_autonomy(
            capability_name=spec.capability_name,
            default_level=spec.default_autonomy_level,
            control=control,
        )

    def run_daily_briefing(
        self,
        ctx: TenantContext,
        *,
        overdue_leads_count: int,
        pending_proposals_count: int,
        overdue_returns_count: int,
        aged_inventory_count: int,
    ) -> DailyDealershipBriefing:
        """Execute deterministic daily briefing for 'Savitar, run my dealership today'."""
        executed: list[str] = []
        paused: list[str] = []
        awaiting: list[str] = []

        for code in (
            "inventory_monitoring",
            "exception_detection",
            "business_reporting",
            "lead_recovery",
            "test_drive_coordination",
        ):
            spec, decision = self.evaluate_workflow(code)
            if not decision.allowed_to_run:
                paused.append(f"{code}:{decision.reason_code}")
            elif decision.requires_human_approval:
                awaiting.append(code)
            else:
                executed.append(code)

        risks: list[str] = []
        if overdue_returns_count > 0:
            risks.append(f"{overdue_returns_count} test-drive vehicle(s) overdue for return.")
        if aged_inventory_count > 0:
            risks.append(f"{aged_inventory_count} vehicle(s) ageing beyond threshold.")
        if paused:
            risks.append(f"{len(paused)} workflow(s) paused or restricted by dealership policy.")

        envelope = DecisionEnvelope(
            facts={
                "overdue_leads_count": overdue_leads_count,
                "pending_proposals_count": pending_proposals_count,
                "overdue_returns_count": overdue_returns_count,
                "aged_inventory_count": aged_inventory_count,
            },
            rules_applied=(
                "workflow_kill_switch_checked",
                "human_approval_preserved_for_level_2",
                "deterministic_counts_only",
            ),
            interpretations=(
                (
                    "Immediate attention needed on overdue vehicle returns."
                    if overdue_returns_count > 0
                    else "No overdue vehicle returns reported."
                ),
            ),
            recommendation=RecommendationSummary(
                finding=(
                    f"{overdue_leads_count} overdue leads, "
                    f"{pending_proposals_count} pending proposals, "
                    f"{overdue_returns_count} overdue returns."
                ),
                evidence_refs=("leads:overdue", "proposals:pending", "bookings:overdue_returns"),
                why_it_matters="Recovering overdue leads and clearing return alerts protects revenue and inventory accuracy.",
                recommended_next_step=(
                    "Review pending proposals and follow up on overdue returns first."
                    if (pending_proposals_count or overdue_returns_count)
                    else "Continue monitoring incoming enquiries and stock readiness."
                ),
                risks_or_missing_info=tuple(risks),
                approval_required=bool(pending_proposals_count > 0 or awaiting),
            ),
            executed_actions=tuple(executed),
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="savitar_daily_briefing_generated",
                capability_name="operations.daily_briefing",
                target_type="tenant",
                target_id=ctx.tenant_id,
                after_state={"executed_count": len(executed), "paused_count": len(paused)},
            )
        return DailyDealershipBriefing(
            tenant_id=ctx.tenant_id,
            executed_workflows=executed,
            paused_or_restricted=paused,
            awaiting_approval=awaiting,
            decision=envelope,
        )
