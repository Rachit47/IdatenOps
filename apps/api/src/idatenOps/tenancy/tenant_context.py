"""TenantContext derived strictly from verified backend identity."""

from __future__ import annotations

from dataclasses import dataclass

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.infrastructure.errors import (
    AuthorizationError,
    TenantIsolationError,
)


@dataclass(frozen=True, slots=True)
class TenantContext:
    """Verified multi-tenant security boundary attached to each operation."""

    tenant_id: int
    actor: AuthenticatedActor
    cross_tenant_override: bool = False

    def assert_record_tenant(self, record_tenant_id: int | None) -> None:
        """Fail closed if a fetched record belongs to another dealership."""
        if record_tenant_id is None or record_tenant_id != self.tenant_id:
            raise TenantIsolationError(
                "Requested resource is outside the authenticated dealership scope."
            )

    def assert_customer_self(self, owner_user_id: int, owner_prospect_id: int | None = None) -> None:
        """Ensure customer identities can access strictly their own records."""
        if self.actor.identity_type is not IdentityType.CUSTOMER:
            return
        if owner_user_id != self.actor.user_id:
            raise AuthorizationError(
                "Customers may only access their own records.",
                error_code="customer_isolation_violation",
            )
        if owner_prospect_id is not None and owner_prospect_id != self.actor.linked_prospect_id:
            raise AuthorizationError(
                "Customers may only access their own linked enquiries.",
                error_code="customer_isolation_violation",
            )

    def assert_location_access(self, location_id: int) -> None:
        """Enforce location assignment scoping when the actor has restricted locations."""
        if self.actor.is_platform_admin or self.actor.identity_type is IdentityType.DEALERSHIP_OWNER:
            return
        if self.actor.location_ids and location_id not in self.actor.location_ids:
            raise AuthorizationError(
                "You are not assigned to this retail location.",
                error_code="location_access_denied",
            )


def resolve_tenant_context(
    actor: AuthenticatedActor,
    *,
    requested_tenant_id: int | None = None,
) -> TenantContext:
    """Resolve and verify tenant scope; never trust an untrusted client tenant_id."""
    if actor.is_platform_admin:
        effective = requested_tenant_id or actor.tenant_id
        if effective is None or effective <= 0:
            raise TenantIsolationError(
                "Platform administrator must specify a valid target tenant ID."
            )
        return TenantContext(
            tenant_id=effective,
            actor=actor,
            cross_tenant_override=(effective != actor.tenant_id),
        )

    if actor.tenant_id is None or actor.tenant_id <= 0:
        raise TenantIsolationError("Authenticated account has no assigned dealership.")

    if requested_tenant_id is not None and requested_tenant_id != actor.tenant_id:
        raise TenantIsolationError(
            "Cross-tenant access denied: requested tenant does not match your account."
        )

    return TenantContext(tenant_id=actor.tenant_id, actor=actor)
