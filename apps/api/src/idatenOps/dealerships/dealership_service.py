"""Dealership registration, settings, location, and flexible team service."""

from __future__ import annotations

from idatenops.audit.audit_service import AuditService
from idatenops.auth.auth_models import IdentityType
from idatenops.auth.auth_repository import AuthRepository
from idatenops.auth.auth_security import hash_password
from idatenops.dealerships.dealership_models import (
    DealershipProfile,
    DealershipRegisterRequest,
    DealershipSettingsUpdate,
    RetailLocationCreate,
    RetailLocationView,
    TeamCreateRequest,
    TeamView,
)
from idatenops.dealerships.dealership_repository import DealershipRepository
from idatenops.infrastructure.errors import (
    ConflictError,
    NotFoundError,
    ValidationAppError,
)
from idatenops.tenancy.tenant_context import TenantContext

_OFFICIAL_CHANNELS = frozenset({"whatsapp_business", "email", "sms", "in_app"})


class DealershipService:
    """Tenant-scoped dealership profile, locations, and flexible team management."""

    def __init__(
        self,
        repo: DealershipRepository,
        *,
        auth_repo: AuthRepository | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._repo = repo
        self._auth_repo = auth_repo
        self._audit = audit_service

    def register_dealership(self, payload: DealershipRegisterRequest) -> tuple[int, int]:
        """Register a dealership tenant and its initial Dealership Owner account.

        Email uniqueness is scoped per tenant (uq_user_tenant_email), so the same
        owner email may register multiple independent dealerships.
        """
        if self._auth_repo is None:
            raise RuntimeError("AuthRepository is required for dealership registration.")
        try:
            pw_hash = hash_password(payload.owner_password)
        except ValueError as exc:
            raise ValidationAppError(str(exc)) from exc
        tenant_id = self._repo.create_tenant(
            tenant_code=payload.tenant_code,
            display_name=payload.display_name,
            legal_name=payload.legal_name,
            primary_city=payload.primary_city,
            primary_state=payload.primary_state,
            timezone=payload.timezone,
        )
        owner_id = self._auth_repo.create_user(
            tenant_id=tenant_id,
            identity_type=IdentityType.DEALERSHIP_OWNER,
            email=payload.owner_email.strip().lower(),
            display_name=payload.owner_display_name,
            password_hash=pw_hash,
        )
        return tenant_id, owner_id

    def get_profile(self, ctx: TenantContext) -> DealershipProfile:
        profile = self._repo.get_tenant(ctx.tenant_id)
        if profile is None:
            raise NotFoundError("Dealership not found.")
        return profile

    def update_settings(self, ctx: TenantContext, payload: DealershipSettingsUpdate) -> None:
        updates = payload.model_dump(exclude_none=True)
        if "enabled_channels" in updates:
            invalid = set(updates["enabled_channels"]) - _OFFICIAL_CHANNELS
            if invalid:
                raise ValidationAppError(
                    f"Unsupported communication channels: {sorted(invalid)}. "
                    f"Allowed official channels: {sorted(_OFFICIAL_CHANNELS)}."
                )
        if not updates:
            return
        self._repo.update_settings(
            tenant_id=ctx.tenant_id,
            updates=updates,
            updated_by_user_id=ctx.actor.user_id,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="dealership_settings_updated",
                target_type="tenant",
                target_id=ctx.tenant_id,
                after_state=updates,
            )

    def create_location(self, ctx: TenantContext, payload: RetailLocationCreate) -> int:
        location_id = self._repo.create_location(tenant_id=ctx.tenant_id, payload=payload)
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="retail_location_created",
                target_type="retail_location",
                target_id=location_id,
                after_state={"location_code": payload.location_code, "city": payload.city},
            )
        return location_id

    def list_locations(self, ctx: TenantContext) -> list[RetailLocationView]:
        return self._repo.list_locations(tenant_id=ctx.tenant_id)

    def create_team(self, ctx: TenantContext, payload: TeamCreateRequest) -> int:
        if payload.location_id is not None:
            ctx.assert_location_access(payload.location_id)
            checker = getattr(self._repo, "location_exists", None)
            if checker is not None and not checker(
                tenant_id=ctx.tenant_id, location_id=payload.location_id
            ):
                raise NotFoundError("Retail location not found in this dealership.")
        try:
            team_id = self._repo.create_team(tenant_id=ctx.tenant_id, payload=payload)
        except ValueError as exc:
            raise NotFoundError("Retail location not found in this dealership.") from exc
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="team_created",
                target_type="team",
                target_id=team_id,
                after_state={"team_code": payload.team_code},
            )
        return team_id

    def assign_user_to_team(self, ctx: TenantContext, *, team_id: int, user_id: int) -> None:
        ok = self._repo.assign_user_to_team(
            tenant_id=ctx.tenant_id, team_id=team_id, user_id=user_id
        )
        if not ok:
            raise NotFoundError("Team or user not found in this dealership.")
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="user_assigned_to_team",
                target_type="team",
                target_id=team_id,
                after_state={"user_id": user_id},
            )

    def list_teams(self, ctx: TenantContext) -> list[TeamView]:
        return self._repo.list_teams(tenant_id=ctx.tenant_id)
