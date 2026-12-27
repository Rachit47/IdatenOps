"""Tenant-scoped CRM service for prospects, leads, notes, duplicates, and pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol
from uuid import uuid4

from idatenops.audit.audit_service import AuditService
from idatenops.infrastructure.errors import (
    ConflictError,
    NotFoundError,
    ValidationAppError,
)
from idatenops.leads.crm_models import (
    ALLOWED_STAGE_TRANSITIONS,
    TERMINAL_LEAD_STAGES,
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
from idatenops.tenancy.tenant_context import TenantContext


class CRMRepository(Protocol):
    def create_prospect(self, *, tenant_id: int, prospect_code: str, data: ProspectCreate) -> ProspectView: ...
    def get_prospect(self, *, tenant_id: int, prospect_id: int) -> ProspectView | None: ...
    def create_lead(self, *, tenant_id: int, lead_code: str, data: LeadCreate) -> LeadRecordView: ...
    def get_lead(self, *, tenant_id: int, lead_id: int) -> LeadRecordView | None: ...
    def list_leads(self, *, tenant_id: int, filters: LeadFilterParams, now_utc: datetime) -> tuple[list[LeadRecordView], int]: ...
    def update_lead_stage(
        self,
        *,
        tenant_id: int,
        lead_id: int,
        new_stage: LeadStage,
        closed_at_utc: datetime | None,
        closed_reason: str | None,
    ) -> LeadRecordView: ...
    def assign_lead(self, *, tenant_id: int, lead_id: int, team_member_id: int | None) -> LeadRecordView: ...
    def add_note(
        self,
        *,
        tenant_id: int,
        lead_id: int,
        author_user_id: int | None,
        author_type: str,
        note: LeadNoteCreate,
    ) -> LeadNoteView: ...
    def list_notes(self, *, tenant_id: int, lead_id: int, include_private: bool = True) -> list[LeadNoteView]: ...
    def find_open_leads_for_prospect(self, *, tenant_id: int, prospect_id: int) -> list[LeadRecordView]: ...
    def pipeline_counts(self, *, tenant_id: int) -> dict[str, int]: ...


class CRMService:
    """Shared CRM service enforcing tenant isolation, state transitions, and audit logs."""

    def __init__(
        self,
        repo: CRMRepository,
        *,
        audit_service: AuditService | None = None,
    ) -> None:
        self._repo = repo
        self._audit = audit_service

    def create_prospect(self, ctx: TenantContext, data: ProspectCreate) -> ProspectView:
        code = f"PRO-{uuid4().hex[:10].upper()}"
        prospect = self._repo.create_prospect(tenant_id=ctx.tenant_id, prospect_code=code, data=data)
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="prospect_created",
                target_type="prospect",
                target_id=prospect.prospect_id,
                after_state={"prospect_code": prospect.prospect_code, "city": prospect.city},
            )
        return prospect

    def detect_duplicates(
        self,
        ctx: TenantContext,
        *,
        prospect_id: int,
        primary_listing_id: int | None = None,
    ) -> list[DuplicateCandidate]:
        """Deterministically detect open duplicate leads for the same prospect."""
        open_leads = self._repo.find_open_leads_for_prospect(
            tenant_id=ctx.tenant_id, prospect_id=prospect_id
        )
        matches: list[DuplicateCandidate] = []
        for lead in open_leads:
            if lead.stage in TERMINAL_LEAD_STAGES:
                continue
            reason = (
                "same_prospect_and_vehicle"
                if (primary_listing_id is not None and lead.primary_listing_id == primary_listing_id)
                else "existing_open_lead_for_prospect"
            )
            matches.append(
                DuplicateCandidate(
                    lead_id=lead.lead_id,
                    lead_code=lead.lead_code,
                    prospect_id=lead.prospect_id,
                    stage=lead.stage,
                    match_reason=reason,
                )
            )
        return matches

    def create_lead(
        self,
        ctx: TenantContext,
        data: LeadCreate,
        *,
        allow_duplicate: bool = False,
    ) -> LeadRecordView:
        ctx.assert_location_access(data.location_id)
        prospect = self._repo.get_prospect(tenant_id=ctx.tenant_id, prospect_id=data.prospect_id)
        if prospect is None:
            raise NotFoundError("Prospect not found in this dealership.")
        if not allow_duplicate:
            dups = self.detect_duplicates(
                ctx,
                prospect_id=data.prospect_id,
                primary_listing_id=data.primary_listing_id,
            )
            if dups:
                raise ConflictError(
                    "An open lead already exists for this prospect.",
                    error_code="duplicate_lead_detected",
                    details={"duplicates": [d.model_dump() for d in dups]},
                )
        code = f"LEAD-{uuid4().hex[:10].upper()}"
        lead = self._repo.create_lead(tenant_id=ctx.tenant_id, lead_code=code, data=data)
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="lead_created",
                target_type="sales_lead",
                target_id=lead.lead_id,
                after_state={"lead_code": lead.lead_code, "stage": lead.stage.value},
            )
        return lead

    def get_lead(self, ctx: TenantContext, lead_id: int) -> LeadRecordView:
        lead = self._repo.get_lead(tenant_id=ctx.tenant_id, lead_id=lead_id)
        if lead is None:
            raise NotFoundError("Lead not found.")
        ctx.assert_record_tenant(lead.tenant_id)
        ctx.assert_location_access(lead.location_id)
        return lead

    def search_leads(
        self,
        ctx: TenantContext,
        filters: LeadFilterParams,
        *,
        now_utc: datetime | None = None,
    ) -> tuple[list[LeadRecordView], int]:
        return self._repo.list_leads(
            tenant_id=ctx.tenant_id,
            filters=filters,
            now_utc=now_utc or datetime.now(timezone.utc),
        )

    def transition_stage(
        self,
        ctx: TenantContext,
        *,
        lead_id: int,
        new_stage: LeadStage,
        reason: str | None = None,
        now_utc: datetime | None = None,
    ) -> LeadRecordView:
        lead = self.get_lead(ctx, lead_id)
        if new_stage is lead.stage:
            return lead
        if new_stage not in ALLOWED_STAGE_TRANSITIONS[lead.stage]:
            raise ValidationAppError(
                f"Cannot transition lead from '{lead.stage.value}' to '{new_stage.value}'.",
                error_code="invalid_lead_stage_transition",
            )
        if new_stage in {LeadStage.LOST, LeadStage.INVALID} and not (reason and reason.strip()):
            raise ValidationAppError("A reason is required when marking a lead lost or invalid.")
        closed_at = (now_utc or datetime.now(timezone.utc)) if new_stage in TERMINAL_LEAD_STAGES else None
        updated = self._repo.update_lead_stage(
            tenant_id=ctx.tenant_id,
            lead_id=lead_id,
            new_stage=new_stage,
            closed_at_utc=closed_at,
            closed_reason=reason.strip() if reason else None,
            expected_stage=lead.stage,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="lead_stage_changed",
                target_type="sales_lead",
                target_id=lead_id,
                before_state={"stage": lead.stage.value},
                after_state={"stage": new_stage.value, "reason": reason},
            )
        return updated

    def assign_lead(
        self,
        ctx: TenantContext,
        *,
        lead_id: int,
        team_member_id: int | None,
    ) -> LeadRecordView:
        lead = self.get_lead(ctx, lead_id)
        updated = self._repo.assign_lead(
            tenant_id=ctx.tenant_id, lead_id=lead_id, team_member_id=team_member_id
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="lead_assigned",
                target_type="sales_lead",
                target_id=lead_id,
                before_state={"assigned_team_member_id": lead.assigned_team_member_id},
                after_state={"assigned_team_member_id": team_member_id},
            )
        return updated

    def add_note(self, ctx: TenantContext, *, lead_id: int, note: LeadNoteCreate) -> LeadNoteView:
        self.get_lead(ctx, lead_id)
        created = self._repo.add_note(
            tenant_id=ctx.tenant_id,
            lead_id=lead_id,
            author_user_id=ctx.actor.user_id,
            author_type=ctx.actor.actor_type.value,
            note=note,
        )
        if self._audit:
            # Never log raw note body into audit logs.
            self._audit.record(
                ctx=ctx,
                action_name="lead_note_added",
                target_type="sales_lead",
                target_id=lead_id,
                after_state={"lead_note_id": created.lead_note_id, "is_private": note.is_private},
            )
        return created

    def list_notes(self, ctx: TenantContext, *, lead_id: int) -> list[LeadNoteView]:
        """Return internal notes; strictly blocked for customer identities."""
        if ctx.actor.is_customer:
            raise ValidationAppError("Customers cannot view internal lead notes.")
        self.get_lead(ctx, lead_id)
        return self._repo.list_notes(tenant_id=ctx.tenant_id, lead_id=lead_id, include_private=True)

    def pipeline_summary(self, ctx: TenantContext) -> dict[str, int]:
        return self._repo.pipeline_counts(tenant_id=ctx.tenant_id)
