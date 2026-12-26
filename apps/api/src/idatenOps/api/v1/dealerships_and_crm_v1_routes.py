"""Versioned /api/v1 routes for dealerships, locations, flexible teams, prospects, and CRM leads."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from idatenops.audit.audit_service import AuditService, MySQLAuditRepository
from idatenops.auth.auth_repository import MySQLAuthRepository
from idatenops.dealerships.dealership_models import (
    DealershipProfile,
    DealershipRegisterRequest,
    DealershipSettingsUpdate,
    RetailLocationCreate,
    RetailLocationView,
    TeamCreateRequest,
    TeamView,
)
from idatenops.dealerships.dealership_repository import MySQLDealershipRepository
from idatenops.dealerships.dealership_service import DealershipService
from idatenops.infrastructure.database import get_db_session
from idatenops.leads.crm_models import (
    DuplicateCandidate,
    LeadCreate,
    LeadFilterParams,
    LeadNoteCreate,
    LeadNoteView,
    LeadRecordView,
    LeadStage,
    ProspectCreate,
    ProspectView,
)
from idatenops.leads.crm_repository import MySQLCRMRepository
from idatenops.leads.crm_service import CRMService
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.tenancy.tenant_dependencies import require_permission

router = APIRouter(prefix="/api/v1", tags=["Dealerships & CRM (v1)"])


def get_dealership_service(
    session: Annotated[Session, Depends(get_db_session)],
) -> DealershipService:
    return DealershipService(
        MySQLDealershipRepository(session),
        auth_repo=MySQLAuthRepository(session),
        audit_service=AuditService(MySQLAuditRepository(session)),
    )


def get_crm_service(
    session: Annotated[Session, Depends(get_db_session)],
) -> CRMService:
    return CRMService(
        MySQLCRMRepository(session),
        audit_service=AuditService(MySQLAuditRepository(session)),
    )


class DealershipRegisterResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: int
    owner_user_id: int


class PaginatedLeadsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[LeadRecordView]
    total: int
    page: int
    page_size: int


class LeadStageUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_stage: LeadStage
    reason: str | None = Field(default=None, max_length=300)


class LeadAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    team_member_id: int | None = Field(default=None, gt=0)


class TeamAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(gt=0)


@router.post("/dealerships/register", response_model=DealershipRegisterResponse, status_code=status.HTTP_201_CREATED)
def register_dealership(
    body: DealershipRegisterRequest,
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[DealershipService, Depends(get_dealership_service)],
) -> DealershipRegisterResponse:
    tenant_id, owner_id = service.register_dealership(body)
    session.commit()
    return DealershipRegisterResponse(tenant_id=tenant_id, owner_user_id=owner_id)


@router.get("/dealerships/me", response_model=DealershipProfile)
def get_my_dealership(
    ctx: Annotated[TenantContext, Depends(require_permission("locations.read"))],
    service: Annotated[DealershipService, Depends(get_dealership_service)],
) -> DealershipProfile:
    return service.get_profile(ctx)


@router.patch("/dealerships/settings", status_code=status.HTTP_200_OK)
def update_dealership_settings(
    body: DealershipSettingsUpdate,
    ctx: Annotated[TenantContext, Depends(require_permission("tenant.manage", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[DealershipService, Depends(get_dealership_service)],
) -> dict[str, bool]:
    service.update_settings(ctx, body)
    session.commit()
    return {"updated": True}


@router.post("/locations", status_code=status.HTTP_201_CREATED)
def create_location(
    body: RetailLocationCreate,
    ctx: Annotated[TenantContext, Depends(require_permission("locations.manage", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[DealershipService, Depends(get_dealership_service)],
) -> dict[str, int]:
    loc_id = service.create_location(ctx, body)
    session.commit()
    return {"location_id": loc_id}


@router.get("/locations", response_model=list[RetailLocationView])
def list_locations(
    ctx: Annotated[TenantContext, Depends(require_permission("locations.read"))],
    service: Annotated[DealershipService, Depends(get_dealership_service)],
) -> list[RetailLocationView]:
    return service.list_locations(ctx)


@router.post("/teams", status_code=status.HTTP_201_CREATED)
def create_team(
    body: TeamCreateRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("teams.manage", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[DealershipService, Depends(get_dealership_service)],
) -> dict[str, int]:
    team_id = service.create_team(ctx, body)
    session.commit()
    return {"team_id": team_id}


@router.post("/teams/{team_id}/members", status_code=status.HTTP_200_OK)
def assign_team_member(
    team_id: Annotated[int, Path(gt=0)],
    body: TeamAssignRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("teams.manage", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[DealershipService, Depends(get_dealership_service)],
) -> dict[str, bool]:
    service.assign_user_to_team(ctx, team_id=team_id, user_id=body.user_id)
    session.commit()
    return {"assigned": True}


@router.get("/teams", response_model=list[TeamView])
def list_teams(
    ctx: Annotated[TenantContext, Depends(require_permission("locations.read"))],
    service: Annotated[DealershipService, Depends(get_dealership_service)],
) -> list[TeamView]:
    return service.list_teams(ctx)


@router.post("/prospects", response_model=ProspectView, status_code=status.HTTP_201_CREATED)
def create_prospect(
    body: ProspectCreate,
    ctx: Annotated[TenantContext, Depends(require_permission("leads.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CRMService, Depends(get_crm_service)],
) -> ProspectView:
    created = service.create_prospect(ctx, body)
    session.commit()
    return created


@router.get("/leads/duplicates", response_model=list[DuplicateCandidate])
def check_lead_duplicates(
    prospect_id: Annotated[int, Query(gt=0)],
    ctx: Annotated[TenantContext, Depends(require_permission("leads.read"))],
    service: Annotated[CRMService, Depends(get_crm_service)],
    primary_listing_id: Annotated[int | None, Query(gt=0)] = None,
) -> list[DuplicateCandidate]:
    return service.detect_duplicates(
        ctx, prospect_id=prospect_id, primary_listing_id=primary_listing_id
    )


@router.get("/leads/pipeline", response_model=dict[str, int])
def get_pipeline(
    ctx: Annotated[TenantContext, Depends(require_permission("leads.read"))],
    service: Annotated[CRMService, Depends(get_crm_service)],
) -> dict[str, int]:
    return service.pipeline_summary(ctx)


@router.post("/leads", response_model=LeadRecordView, status_code=status.HTTP_201_CREATED)
def create_lead(
    body: LeadCreate,
    ctx: Annotated[TenantContext, Depends(require_permission("leads.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CRMService, Depends(get_crm_service)],
    allow_duplicate: Annotated[bool, Query()] = False,
) -> LeadRecordView:
    created = service.create_lead(ctx, body, allow_duplicate=allow_duplicate)
    session.commit()
    return created


@router.get("/leads", response_model=PaginatedLeadsResponse)
def list_leads(
    ctx: Annotated[TenantContext, Depends(require_permission("leads.read"))],
    service: Annotated[CRMService, Depends(get_crm_service)],
    stage: LeadStage | None = None,
    location_id: Annotated[int | None, Query(gt=0)] = None,
    assigned_team_member_id: Annotated[int | None, Query(gt=0)] = None,
    preferred_body_type: Annotated[str | None, Query(max_length=32)] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    overdue_only: bool = False,
    sort_by: Annotated[str, Query(pattern="^(created_at|next_follow_up_at|stage|lead_id)$")] = "created_at",
    sort_dir: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedLeadsResponse:
    filters = LeadFilterParams(
        stage=stage,
        location_id=location_id,
        assigned_team_member_id=assigned_team_member_id,
        preferred_body_type=preferred_body_type,
        search=search,
        overdue_only=overdue_only,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    items, total = service.search_leads(ctx, filters)
    return PaginatedLeadsResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/leads/{lead_id}", response_model=LeadRecordView)
def get_lead(
    lead_id: Annotated[int, Path(gt=0)],
    ctx: Annotated[TenantContext, Depends(require_permission("leads.read"))],
    service: Annotated[CRMService, Depends(get_crm_service)],
) -> LeadRecordView:
    return service.get_lead(ctx, lead_id)


@router.patch("/leads/{lead_id}/stage", response_model=LeadRecordView)
def update_lead_stage(
    lead_id: Annotated[int, Path(gt=0)],
    body: LeadStageUpdateRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("leads.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CRMService, Depends(get_crm_service)],
) -> LeadRecordView:
    updated = service.transition_stage(ctx, lead_id=lead_id, new_stage=body.new_stage, reason=body.reason)
    session.commit()
    return updated


@router.patch("/leads/{lead_id}/assign", response_model=LeadRecordView)
def assign_lead(
    lead_id: Annotated[int, Path(gt=0)],
    body: LeadAssignRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("leads.assign"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CRMService, Depends(get_crm_service)],
) -> LeadRecordView:
    updated = service.assign_lead(ctx, lead_id=lead_id, team_member_id=body.team_member_id)
    session.commit()
    return updated


@router.post("/leads/{lead_id}/notes", response_model=LeadNoteView, status_code=status.HTTP_201_CREATED)
def add_lead_note(
    lead_id: Annotated[int, Path(gt=0)],
    body: LeadNoteCreate,
    ctx: Annotated[TenantContext, Depends(require_permission("leads.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CRMService, Depends(get_crm_service)],
) -> LeadNoteView:
    created = service.add_note(ctx, lead_id=lead_id, note=body)
    session.commit()
    return created


@router.get("/leads/{lead_id}/notes", response_model=list[LeadNoteView])
def list_lead_notes(
    lead_id: Annotated[int, Path(gt=0)],
    ctx: Annotated[TenantContext, Depends(require_permission("leads.read"))],
    service: Annotated[CRMService, Depends(get_crm_service)],
) -> list[LeadNoteView]:
    return service.list_notes(ctx, lead_id=lead_id)
