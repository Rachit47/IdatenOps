"""FastAPI dependency guards for verified identity, permissions, and tenancy."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, Request

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.auth.auth_security import actor_from_token_payload, decode_token
from idatenops.infrastructure.errors import (
    AuthenticationError,
    AuthorizationError,
)
from idatenops.infrastructure.logging import bind_log_context
from idatenops.tenancy.tenant_context import TenantContext, resolve_tenant_context


def get_current_actor(
    request: Request,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> AuthenticatedActor:
    """Verify the Bearer JWT access token and return the authenticated actor."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthenticationError(
            "Missing Bearer authentication token.",
            error_code="missing_bearer_token",
        )
    token = authorization[7:].strip()
    if not token:
        raise AuthenticationError("Empty Bearer token.", error_code="empty_bearer_token")

    settings = request.app.state.settings
    secret = settings.require_jwt_secret()
    payload = decode_token(
        token,
        secret_key=secret,
        algorithm=settings.jwt_algorithm,
        expected_type="access",
    )
    actor = actor_from_token_payload(payload)
    bind_log_context(
        tenant_id=actor.tenant_id,
        actor_type=actor.actor_type.value,
        actor_id=str(actor.user_id),
    )
    return actor


def get_tenant_context(
    actor: Annotated[AuthenticatedActor, Depends(get_current_actor)],
    x_tenant_id: Annotated[int | None, Header(alias="X-Tenant-ID", gt=0)] = None,
) -> TenantContext:
    """Resolve server-verified TenantContext; rejects mismatched X-Tenant-ID."""
    return resolve_tenant_context(actor, requested_tenant_id=x_tenant_id)


def require_human_actor(
    actor: Annotated[AuthenticatedActor, Depends(get_current_actor)],
) -> AuthenticatedActor:
    """Block AI agent and system identities from human-only operations (e.g. approval)."""
    if not actor.is_human:
        raise AuthorizationError(
            "This operation requires a verified human user.",
            error_code="human_actor_required",
        )
    return actor


def require_customer_context(
    ctx: Annotated[TenantContext, Depends(get_tenant_context)],
) -> TenantContext:
    """Ensure the caller is an authenticated customer linked to a prospect record."""
    if ctx.actor.identity_type is not IdentityType.CUSTOMER:
        raise AuthorizationError(
            "This endpoint is reserved for authenticated customers.",
            error_code="customer_identity_required",
        )
    if ctx.actor.linked_prospect_id is None:
        raise AuthorizationError(
            "Customer account is not linked to a prospect profile.",
            error_code="customer_profile_incomplete",
        )
    return ctx


def require_permission(permission: str, *, human_only: bool = False):
    """Build a FastAPI dependency enforcing a specific flexible permission code."""

    def _checker(
        ctx: Annotated[TenantContext, Depends(get_tenant_context)],
    ) -> TenantContext:
        if human_only and not ctx.actor.is_human:
            raise AuthorizationError(
                "This operation requires a verified human user.",
                error_code="human_actor_required",
            )
        if not ctx.actor.has_permission(permission):
            raise AuthorizationError(
                f"Missing required permission: {permission}.",
                error_code="permission_denied",
            )
        return ctx

    return _checker


def require_identity(*allowed: IdentityType):
    """Build a FastAPI dependency allowing only specified primary identities."""
    allowed_set = set(allowed)

    def _checker(
        ctx: Annotated[TenantContext, Depends(get_tenant_context)],
    ) -> TenantContext:
        if ctx.actor.identity_type not in allowed_set:
            raise AuthorizationError(
                "Identity type is not authorized for this resource.",
                error_code="identity_not_authorized",
            )
        return ctx

    return _checker
