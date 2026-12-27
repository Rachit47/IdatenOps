"""Owner Command Centre service combining BI KPIs, alerts, explainability, and kill switches."""

from __future__ import annotations

from idatenops.agent.autonomy_policy import (
    NON_OVERRIDABLE_RESTRICTIONS,
    AutonomyLevel,
    WorkflowControlPolicy,
    WorkflowControlState,
)
from idatenops.agent.dealership_workflows import DEALERSHIP_WORKFLOW_CATALOGUE
from idatenops.audit.audit_service import AuditService
from idatenops.infrastructure.errors import (
    AuthorizationError,
    NotFoundError,
    ValidationAppError,
)
from idatenops.infrastructure.metrics import MetricsRegistry, get_metrics_registry
from idatenops.owner.owner_command_centre_models import (
    OperationalAlertView,
    OwnerDashboardSnapshot,
    SavitarExplanationView,
    WorkflowControlStatusView,
    WorkflowControlUpdateRequest,
)
from idatenops.owner.workflow_controls_repository import WorkflowControlsRepository
from idatenops.reports.business_reports_service import BusinessReportsService
from idatenops.tenancy.tenant_context import TenantContext


class OwnerCommandCentreService:
    """Consolidated owner visibility and governance over AI-operated dealership workflows."""

    def __init__(
        self,
        *,
        reports_service: BusinessReportsService,
        audit_service: AuditService | None = None,
        metrics: MetricsRegistry | None = None,
        controls_repo: WorkflowControlsRepository | None = None,
    ) -> None:
        self._reports = reports_service
        self._audit = audit_service
        self._metrics = metrics or get_metrics_registry()
        self._controls_repo = controls_repo
        self._controls: dict[tuple[int, str], WorkflowControlPolicy] = {}

    def _load_controls(self, tenant_id: int) -> dict[str, WorkflowControlPolicy]:
        if self._controls_repo is not None:
            return self._controls_repo.list_controls(tenant_id=tenant_id)
        return {
            code: policy
            for (tid, code), policy in self._controls.items()
            if tid == tenant_id
        }

    def list_workflow_controls(self, ctx: TenantContext) -> list[WorkflowControlStatusView]:
        stored = self._load_controls(ctx.tenant_id)
        views: list[WorkflowControlStatusView] = []
        for code, spec in sorted(DEALERSHIP_WORKFLOW_CATALOGUE.items()):
            ctrl = stored.get(code)
            is_floor = spec.capability_name in NON_OVERRIDABLE_RESTRICTIONS
            views.append(
                WorkflowControlStatusView(
                    workflow_code=code,
                    title=spec.title,
                    autonomy_level=(
                        AutonomyLevel.LEVEL_3_RESTRICTED
                        if is_floor
                        else (ctrl.autonomy_level if ctrl else spec.default_autonomy_level)
                    ),
                    control_state=(ctrl.control_state if ctrl else WorkflowControlState.ACTIVE),
                    non_overridable_restricted=is_floor,
                    reason_note=(ctrl.reason_note if ctrl else None),
                )
            )
        return views

    def update_workflow_control(
        self,
        ctx: TenantContext,
        *,
        workflow_code: str,
        req: WorkflowControlUpdateRequest,
    ) -> WorkflowControlStatusView:
        if not ctx.actor.is_human:
            raise AuthorizationError(
                "Only a verified human owner/admin may change AI workflow controls.",
                error_code="human_actor_required",
            )
        spec = DEALERSHIP_WORKFLOW_CATALOGUE.get(workflow_code)
        if spec is None:
            raise NotFoundError(f"Unknown workflow code '{workflow_code}'.")
        if (
            spec.capability_name in NON_OVERRIDABLE_RESTRICTIONS
            and req.autonomy_level is not AutonomyLevel.LEVEL_3_RESTRICTED
        ):
            raise ValidationAppError(
                "Mandatory platform safety restrictions cannot be lowered.",
                error_code="platform_safety_floor_violation",
            )
        policy = WorkflowControlPolicy(
            workflow_code=workflow_code,
            autonomy_level=req.autonomy_level,
            control_state=req.control_state,
            reason_note=req.reason_note,
        )
        if self._controls_repo is not None:
            self._controls_repo.upsert_control(
                tenant_id=ctx.tenant_id,
                policy=policy,
                updated_by_user_id=ctx.actor.user_id,
            )
        else:
            self._controls[(ctx.tenant_id, workflow_code)] = policy
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="workflow_control_updated",
                target_type="workflow_control",
                after_state={
                    "workflow_code": workflow_code,
                    "autonomy_level": int(req.autonomy_level),
                    "control_state": req.control_state.value,
                },
            )
        return WorkflowControlStatusView(
            workflow_code=workflow_code,
            title=spec.title,
            autonomy_level=policy.autonomy_level,
            control_state=policy.control_state,
            non_overridable_restricted=spec.capability_name in NON_OVERRIDABLE_RESTRICTIONS,
            reason_note=policy.reason_note,
        )

    def get_dashboard(
        self,
        ctx: TenantContext,
        *,
        overdue_returns_count: int | None = None,
    ) -> OwnerDashboardSnapshot:
        reports = self._reports.get_snapshot(ctx)
        if overdue_returns_count is None:
            fetcher = getattr(
                getattr(self._reports, "_repo", None),
                "fetch_overdue_returns_count",
                None,
            )
            if fetcher is not None:
                from datetime import datetime, timezone

                overdue_returns_count = int(
                    fetcher(tenant_id=ctx.tenant_id, now_utc=datetime.now(timezone.utc))
                )
            else:
                overdue_returns_count = 0
        # Process-wide MetricsRegistry is not tenant-partitioned; expose raw
        # global telemetry only to platform admins to prevent cross-tenant leakage.
        if ctx.actor.is_platform_admin:
            telemetry = self._metrics.snapshot()
            counters = telemetry.get("counters", {})
        else:
            telemetry = {}
            counters = {}

        alerts: list[OperationalAlertView] = []
        if overdue_returns_count > 0:
            alerts.append(
                OperationalAlertView(
                    severity="critical",
                    alert_code="overdue_vehicle_returns",
                    message=f"{overdue_returns_count} test-drive vehicle(s) overdue for return.",
                    count=overdue_returns_count,
                )
            )
        if reports.overdue_leads > 0:
            alerts.append(
                OperationalAlertView(
                    severity="warning",
                    alert_code="overdue_leads",
                    message=f"{reports.overdue_leads} open lead(s) past follow-up deadline.",
                    count=reports.overdue_leads,
                )
            )
        if reports.inventory_ageing.days_over_90 > 0:
            alerts.append(
                OperationalAlertView(
                    severity="warning",
                    alert_code="aged_inventory_90_plus",
                    message=f"{reports.inventory_ageing.days_over_90} available vehicle(s) aged over 90 days.",
                    count=reports.inventory_ageing.days_over_90,
                )
            )
        if reports.pending_proposals > 0:
            alerts.append(
                OperationalAlertView(
                    severity="info",
                    alert_code="pending_approvals",
                    message=f"{reports.pending_proposals} Savitar proposal(s) awaiting human review.",
                    count=reports.pending_proposals,
                )
            )

        return OwnerDashboardSnapshot(
            tenant_id=ctx.tenant_id,
            reports=reports,
            alerts=alerts,
            failed_workflows_count=int(counters.get("workflows_failed_total", 0)),
            ai_runs_count=int(counters.get("workflows_total", 0)),
            automation_controls=self.list_workflow_controls(ctx),
            telemetry=telemetry,
        )

    @staticmethod
    def build_explanation(
        *,
        proposal_id: int,
        action_type: str,
        proposal_status: str,
        decided_by: str | None = None,
        evidence_refs: list | None = None,
        policy_citations: list | None = None,
        rules_checked: tuple[str, ...] = ("permission_checked", "availability_checked", "policy_cited"),
    ) -> SavitarExplanationView:
        """Build safe owner-readable explanation without exposing hidden reasoning."""
        return SavitarExplanationView(
            proposal_id=proposal_id,
            action_type=action_type,
            proposal_status=proposal_status,
            decided_by=decided_by,
            evidence_refs=list(evidence_refs or []),
            policy_citations=list(policy_citations or []),
            rules_checked=rules_checked,
            outcome_summary=(
                f"Proposal {proposal_id} ({action_type}) is currently '{proposal_status}'."
            ),
        )
