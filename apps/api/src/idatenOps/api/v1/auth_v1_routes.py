"""Versioned /api/v1 authentication, invitation, password reset, and user management routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from idatenops.auth.auth_models import (
    AcceptInvitationRequest,
    AuthenticatedActor,
    InvitationRequest,
    LoginRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RefreshTokenRequest,
    TokenPair,
    UserPublicProfile,
)
from idatenops.auth.auth_repository import MySQLAuthRepository
from idatenops.auth.auth_service import AuthService, to_public_profile
from idatenops.infrastructure.database import get_db_session
from idatenops.infrastructure.errors import NotFoundError
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.tenancy.tenant_dependencies import get_current_actor, require_permission

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication (v1)"])


class LoginResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tokens: TokenPair
    user: UserPublicProfile


class InvitationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invitation_id: int
    invitation_token: str


class UserActiveUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


def get_auth_service(
    request: Request,
    session: Annotated[Session, Depends(get_db_session)],
) -> AuthService:
    settings = request.app.state.settings
    return AuthService(
        MySQLAuthRepository(session),
        jwt_secret_key=settings.require_jwt_secret(),
        jwt_algorithm=settings.jwt_algorithm,
        access_ttl_minutes=settings.jwt_access_ttl_minutes,
        refresh_ttl_days=settings.jwt_refresh_ttl_days,
    )


@router.post("/login", response_model=LoginResponse)
def login(
    body: LoginRequest,
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> LoginResponse:
    tokens, profile = service.login(
        email=body.email,
        password=body.password,
        tenant_id=body.tenant_id,
        device_label=body.device_label,
    )
    session.commit()
    return LoginResponse(tokens=tokens, user=profile)


@router.post("/refresh", response_model=TokenPair)
def refresh_tokens(
    body: RefreshTokenRequest,
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenPair:
    pair = service.refresh(refresh_token=body.refresh_token)
    session.commit()
    return pair


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    body: RefreshTokenRequest,
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> dict[str, bool]:
    revoked = service.logout(refresh_token=body.refresh_token)
    session.commit()
    return {"revoked": revoked}


@router.get("/me", response_model=AuthenticatedActor)
def get_me(
    actor: Annotated[AuthenticatedActor, Depends(get_current_actor)],
) -> AuthenticatedActor:
    return actor


@router.post(
    "/invitations",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_invitation(
    body: InvitationRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("users.manage", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> InvitationResponse:
    invitation_id, raw_token = service.create_invitation(
        inviter=ctx.actor,
        tenant_id=ctx.tenant_id,
        email=body.email,
        identity_type=body.identity_type,
        permission_codes=body.permission_codes,
        expires_in_hours=body.expires_in_hours,
    )
    session.commit()
    return InvitationResponse(invitation_id=invitation_id, invitation_token=raw_token)


@router.post("/invitations/accept", response_model=UserPublicProfile, status_code=status.HTTP_201_CREATED)
def accept_invitation(
    body: AcceptInvitationRequest,
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserPublicProfile:
    profile = service.accept_invitation(
        token=body.token,
        display_name=body.display_name,
        password=body.password,
    )
    session.commit()
    return profile


@router.post("/password-reset/request", status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(
    body: PasswordResetRequest,
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> dict[str, str]:
    # Never disclose whether the email exists.
    service.request_password_reset(email=body.email, tenant_id=body.tenant_id)
    session.commit()
    return {"message": "If an active account exists for that email, a reset link will be sent."}


@router.post("/password-reset/confirm", status_code=status.HTTP_200_OK)
def confirm_password_reset(
    body: PasswordResetConfirmRequest,
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> dict[str, bool]:
    service.confirm_password_reset(token=body.token, new_password=body.new_password)
    session.commit()
    return {"password_reset": True}


@router.patch("/users/{user_id}/status", status_code=status.HTTP_200_OK)
def update_user_status(
    user_id: Annotated[int, Path(gt=0)],
    body: UserActiveUpdateRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("users.manage", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
) -> dict[str, object]:
    repo = MySQLAuthRepository(session)
    updated = repo.set_user_active(
        tenant_id=ctx.tenant_id if not ctx.actor.is_platform_admin else None,
        user_id=user_id,
        is_active=body.is_active,
    )
    if not updated:
        raise NotFoundError("User not found in this dealership.")
    session.commit()
    return {"user_id": user_id, "is_active": body.is_active}
