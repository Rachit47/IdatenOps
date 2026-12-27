"""Unit and security tests for OwnerCommandCentreService."""

from __future__ import annotations

import pytest

from idatenops.agent.autonomy_policy import AutonomyLevel, WorkflowControlState
from idatenops.audit.audit_service import AuditEntryCreate, AuditService
from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.infrastructure.errors import AuthorizationError, NotFoundError
from idatenops.infrastructure.metrics import MetricsRegistry
from idatenops.owner.owner_command_centre_models import WorkflowControlUpdateRequest
from idatenops.owner.owner_command_centre_service import OwnerCommandCentreService
from idatenops.reports.business_reports_models import InventoryAgeingBuckets
from idatenops.reports.business_reports_service import BusinessReportsService
from idatenops.tenancy.tenant_context import TenantContext


def _ctx(identity_type: IdentityType = IdentityType.DEALERSHIP_OWNER) -> TenantContext:
    return TenantContext(
        tenant_id=3,
        actor=AuthenticatedActor(
            user_id=9, tenant_id=3, identity_type=identity_type,
            email="u@dealer.test", display_name="User",
        ),
    )


def test_owner_dashboard_alerts_kill_switches_and_explainability():
    class FakeReportsRepo:
        def fetch_raw_metrics(self, *, tenant_id, now_utc):
            return {
                "total_leads": 10, "new_leads": 2, "overdue_leads": 3, "won_leads": 1,
                "total_tasks": 5, "completed_tasks": 2, "test_drives_booked": 4,
                "test_drives_completed": 2, "stock_available": 6, "stock_reserved": 1,
                "stock_sold": 3, "stock_withdrawn": 0, "pending_proposals": 2,
                "inventory_ageing": InventoryAgeingBuckets(
                    days_0_to_30=3, days_31_to_60=1, days_61_to_90=0, days_over_90=2
                ),
            }

    audits: list[AuditEntryCreate] = []

    class CaptureAudit:
        def insert(self, e: AuditEntryCreate) -> int:
            audits.append(e)
            return len(audits)
        def list_for_tenant(self, **_kw): return []

    metrics = MetricsRegistry()
    metrics.record_workflow(status="failed", duration_ms=100.0)
    svc = OwnerCommandCentreService(
        reports_service=BusinessReportsService(FakeReportsRepo()),
        audit_service=AuditService(CaptureAudit()),
        metrics=metrics,
    )

    dash = svc.get_dashboard(_ctx(), overdue_returns_count=1)
    codes = {a.alert_code for a in dash.alerts}
    assert codes == {
        "overdue_vehicle_returns",
        "overdue_leads",
        "aged_inventory_90_plus",
        "pending_approvals",
    }
    # Dealership owners must NOT receive global cross-tenant process metrics.
    assert dash.failed_workflows_count == 0
    assert dash.telemetry == {}
    platform_dash = svc.get_dashboard(_ctx(IdentityType.PLATFORM_ADMIN), overdue_returns_count=1)
    assert platform_dash.failed_workflows_count == 1
    assert len(dash.automation_controls) == 13

    # AI agent blocked from altering workflow controls
    with pytest.raises(AuthorizationError):
        svc.update_workflow_control(
            _ctx(IdentityType.AI_AGENT),
            workflow_code="lead_recovery",
            req=WorkflowControlUpdateRequest(
                autonomy_level=AutonomyLevel.LEVEL_1_AUTONOMOUS,
                control_state=WorkflowControlState.ACTIVE,
            ),
        )

    with pytest.raises(NotFoundError):
        svc.update_workflow_control(
            _ctx(),
            workflow_code="nonexistent_wf",
            req=WorkflowControlUpdateRequest(
                autonomy_level=AutonomyLevel.LEVEL_2_APPROVAL_REQUIRED,
                control_state=WorkflowControlState.PAUSED,
            ),
        )

    paused = svc.update_workflow_control(
        _ctx(),
        workflow_code="lead_recovery",
        req=WorkflowControlUpdateRequest(
            autonomy_level=AutonomyLevel.LEVEL_2_APPROVAL_REQUIRED,
            control_state=WorkflowControlState.PAUSED,
            reason_note="Reviewing templates",
        ),
    )
    assert paused.control_state is WorkflowControlState.PAUSED
    assert audits[-1].action_name == "workflow_control_updated"

    exp = svc.build_explanation(
        proposal_id=77, action_type="book_test_drive", proposal_status="pending",
        evidence_refs=["act:101"], policy_citations=["DOC-005:v1.0"],
    )
    assert exp.proposal_id == 77
    assert "DOC-005:v1.0" in exp.policy_citations


def test_owner_workflow_controls_persist_via_repository_across_instances():
    backing: dict[tuple[int, str], object] = {}

    class FakeControlsRepo:
        def upsert_control(self, *, tenant_id, policy, updated_by_user_id):
            backing[(tenant_id, policy.workflow_code)] = policy
        def list_controls(self, *, tenant_id):
            return {code: pol for (tid, code), pol in backing.items() if tid == tenant_id}

    class EmptyReportsRepo:
        def fetch_raw_metrics(self, **_kw): return {}

    svc1 = OwnerCommandCentreService(
        reports_service=BusinessReportsService(EmptyReportsRepo()),
        controls_repo=FakeControlsRepo(),
    )
    svc1.update_workflow_control(
        _ctx(),
        workflow_code="inventory_monitoring",
        req=WorkflowControlUpdateRequest(
            autonomy_level=AutonomyLevel.LEVEL_2_APPROVAL_REQUIRED,
            control_state=WorkflowControlState.PAUSED,
        ),
    )

    # New service instance (simulates another API worker!) sees persisted pause state.
    svc2 = OwnerCommandCentreService(
        reports_service=BusinessReportsService(EmptyReportsRepo()),
        controls_repo=FakeControlsRepo(),
    )
    controls = {c.workflow_code: c for c in svc2.list_workflow_controls(_ctx())}
    assert controls["inventory_monitoring"].control_state is WorkflowControlState.PAUSED

