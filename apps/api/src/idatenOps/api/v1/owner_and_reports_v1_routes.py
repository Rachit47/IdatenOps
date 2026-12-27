"""Versioned /api/v1 endpoints for Owner Command Centre, BI reports, observability, and human approvals."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from idatenops.actions.approval_service import (
    ActionExecutionError,
    ApprovalError,
    DatabaseOperationFailed,
    InvalidDecision,
    ProposalApprovalService,
    ProposalNotFound,
)
from idatenops.audit.audit_service import AuditService, MySQLAuditRepository
from idatenops.infrastructure.database import get_db_session
from idatenops.infrastructure.metrics import get_metrics_registry
from idatenops.owner.owner_command_centre_models import (
    OwnerDashboardSnapshot,
    WorkflowControlStatusView,
    WorkflowControlUpdateRequest,
)
from idatenops.owner.owner_command_centre_service import OwnerCommandCentreService
from idatenops.owner.workflow_controls_repository import MySQLWorkflowControlsRepository
from idatenops.reports.business_reports_models import BusinessReportsSnapshot
from idatenops.reports.business_reports_repository import MySQLBusinessReportsRepository
from idatenops.reports.business_reports_service import BusinessReportsService
from idatenops.auth.auth_models import IdentityType
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.tenancy.tenant_dependencies import require_identity, require_permission

router = APIRouter(prefix="/api/v1", tags=["Owner, Reports & Proposals (v1)"])

_approval_service = ProposalApprovalService()


def get_reports_service(
    session: Annotated[Session, Depends(get_db_session)],
) -> BusinessReportsService:
    return BusinessReportsService(MySQLBusinessReportsRepository(session))


def get_owner_service(
    session: Annotated[Session, Depends(get_db_session)],
    reports: Annotated[BusinessReportsService, Depends(get_reports_service)],
) -> OwnerCommandCentreService:
    return OwnerCommandCentreService(
        reports_service=reports,
        audit_service=AuditService(MySQLAuditRepository(session)),
        controls_repo=MySQLWorkflowControlsRepository(session),
    )


def get_approval_service() -> ProposalApprovalService:
    return _approval_service


class ProposalDecisionV1Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision_note: str | None = Field(default=None, max_length=500)


class ProposalDecisionV1Response(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: int
    proposal_status: str
    action_type: str
    decided_by: str
    business_record_type: str | None = None
    business_record_id: int | None = None
    reason_code: str | None = None
    replayed: bool = False


@router.get(
    "/reports/summary",
    response_model=BusinessReportsSnapshot,
    summary="Deterministic SQL-backed dealership BI summary",
)
def get_reports_summary(
    ctx: Annotated[TenantContext, Depends(require_permission("reports.read"))],
    service: Annotated[BusinessReportsService, Depends(get_reports_service)],
) -> BusinessReportsSnapshot:
    return service.get_snapshot(ctx)


@router.get(
    "/owner/dashboard",
    response_model=OwnerDashboardSnapshot,
    summary="Consolidated Owner Command Centre snapshot",
)
def get_owner_dashboard(
    ctx: Annotated[TenantContext, Depends(require_permission("owner.dashboard"))],
    owner: Annotated[OwnerCommandCentreService, Depends(get_owner_service)],
) -> OwnerDashboardSnapshot:
    return owner.get_dashboard(ctx)


@router.get(
    "/owner/workflows",
    response_model=list[WorkflowControlStatusView],
    summary="List all 13 AI-operated workflow controls and autonomy levels",
)
def list_owner_workflows(
    ctx: Annotated[TenantContext, Depends(require_permission("ai.govern"))],
    owner: Annotated[OwnerCommandCentreService, Depends(get_owner_service)],
) -> list[WorkflowControlStatusView]:
    return owner.list_workflow_controls(ctx)


@router.put(
    "/owner/workflows/{workflow_code}",
    response_model=WorkflowControlStatusView,
    summary="Pause, resume, restrict, or tune autonomy level for a workflow (human-only)",
)
def update_owner_workflow(
    workflow_code: Annotated[str, Path(min_length=2, max_length=64)],
    body: WorkflowControlUpdateRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("ai.govern", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
    owner: Annotated[OwnerCommandCentreService, Depends(get_owner_service)],
) -> WorkflowControlStatusView:
    updated = owner.update_workflow_control(
        ctx, workflow_code=workflow_code, req=body
    )
    session.commit()
    return updated


@router.get(
    "/observability/metrics",
    summary="Safe runtime latency, workflow, and cost metrics snapshot",
)
def get_observability_metrics(
    actor: Annotated[object, Depends(require_identity(IdentityType.PLATFORM_ADMIN))],
) -> dict[str, Any]:
    del actor
    return get_metrics_registry().snapshot()


def _decide_v1(
    *,
    proposal_id: int,
    decision: str,
    note: str | None,
    ctx: TenantContext,
    approval_service: ProposalApprovalService,
) -> ProposalDecisionV1Response:
    actor_label = ctx.actor.audit_actor_label
    try:
        result = approval_service.decide(
            proposal_id=proposal_id,
            decision=decision,  # type: ignore[arg-type]
            actor_label=actor_label,
            decided_by_user_id=ctx.actor.user_id,
            tenant_id=ctx.tenant_id,
            decision_note=note,
        )
    except ProposalNotFound as exc:
        raise HTTPException(status_code=404, detail="Proposal not found") from exc
    except InvalidDecision as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DatabaseOperationFailed as exc:
        raise HTTPException(
            status_code=503, detail="Database operation failed; no action was confirmed"
        ) from exc
    except (ActionExecutionError, ApprovalError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    get_metrics_registry().record_approval_outcome(result.proposal_status)
    return ProposalDecisionV1Response(
        proposal_id=result.proposal_id,
        proposal_status=result.proposal_status,
        action_type=result.action_type,
        decided_by=actor_label,
        business_record_type=result.business_record_type,
        business_record_id=result.business_record_id,
        reason_code=result.reason_code,
        replayed=result.replayed,
    )


@router.post(
    "/proposals/{proposal_id}/approve",
    response_model=ProposalDecisionV1Response,
    summary="Approve a pending proposal using verified human identity",
)
def approve_proposal_v1(
    proposal_id: Annotated[int, Path(gt=0)],
    body: ProposalDecisionV1Request,
    ctx: Annotated[TenantContext, Depends(require_permission("proposals.approve", human_only=True))],
    approval_service: Annotated[ProposalApprovalService, Depends(get_approval_service)],
) -> ProposalDecisionV1Response:
    return _decide_v1(
        proposal_id=proposal_id,
        decision="approve",
        note=body.decision_note,
        ctx=ctx,
        approval_service=approval_service,
    )


@router.post(
    "/proposals/{proposal_id}/reject",
    response_model=ProposalDecisionV1Response,
    summary="Reject a pending proposal using verified human identity",
)
def reject_proposal_v1(
    proposal_id: Annotated[int, Path(gt=0)],
    body: ProposalDecisionV1Request,
    ctx: Annotated[TenantContext, Depends(require_permission("proposals.approve", human_only=True))],
    approval_service: Annotated[ProposalApprovalService, Depends(get_approval_service)],
) -> ProposalDecisionV1Response:
    return _decide_v1(
        proposal_id=proposal_id,
        decision="reject",
        note=body.decision_note,
        ctx=ctx,
        approval_service=approval_service,
    )
