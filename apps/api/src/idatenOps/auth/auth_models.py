"""Minimal 5-identity authentication, permission, and AI-agent identity models."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class IdentityType(StrEnum):
    """Primary identity classes for IdatenOps.

    No mandatory Sales Executive, Sales Manager, or Inventory Manager roles.
    Staff operate via flexible permission sets, teams, and task ownership.
    """

    PLATFORM_ADMIN = "platform_admin"
    DEALERSHIP_OWNER = "dealership_owner"
    DEALERSHIP_ADMIN = "dealership_admin"
    CUSTOMER = "customer"
    AI_AGENT = "ai_agent"
    SYSTEM = "system"


class ActorType(StrEnum):
    """Audit attribution category distinguishing human, AI, and system actors."""

    HUMAN = "human"
    AI_AGENT = "ai_agent"
    SYSTEM = "system"


def actor_type_for_identity(identity_type: IdentityType) -> ActorType:
    if identity_type is IdentityType.AI_AGENT:
        return ActorType.AI_AGENT
    if identity_type is IdentityType.SYSTEM:
        return ActorType.SYSTEM
    return ActorType.HUMAN


class AuthenticatedActor(BaseModel):
    """Verified caller identity constructed strictly on the backend."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: int = Field(gt=0)
    tenant_id: int | None = Field(default=None, gt=0)
    identity_type: IdentityType
    email: str = Field(min_length=3, max_length=255)
    display_name: str = Field(min_length=1, max_length=120)
    permissions: frozenset[str] = Field(default_factory=frozenset)
    team_ids: frozenset[int] = Field(default_factory=frozenset)
    location_ids: frozenset[int] = Field(default_factory=frozenset)
    linked_prospect_id: int | None = Field(default=None, gt=0)
    linked_team_member_id: int | None = Field(default=None, gt=0)
    acting_agent_code: str | None = Field(default=None, max_length=48)
    requesting_user_id: int | None = Field(default=None, gt=0)

    @property
    def actor_type(self) -> ActorType:
        return actor_type_for_identity(self.identity_type)

    @property
    def is_human(self) -> bool:
        return self.actor_type is ActorType.HUMAN

    @property
    def is_platform_admin(self) -> bool:
        return self.identity_type is IdentityType.PLATFORM_ADMIN

    @property
    def is_customer(self) -> bool:
        return self.identity_type is IdentityType.CUSTOMER

    @property
    def audit_actor_label(self) -> str:
        if self.acting_agent_code:
            return f"ai_agent:{self.acting_agent_code}"[:100]
        return f"{self.identity_type.value}:{self.user_id}"[:100]

    def has_permission(self, permission: str) -> bool:
        if self.is_platform_admin:
            return True
        return permission in self.permissions


class UserAccountRecord(BaseModel):
    """Internal database representation of a user account (never expose password_hash)."""

    model_config = ConfigDict(extra="forbid")

    user_id: int
    tenant_id: int | None
    identity_type: IdentityType
    email: str
    display_name: str
    password_hash: str = Field(repr=False)
    is_active: bool = True
    email_verified: bool = False
    mfa_enabled: bool = False
    linked_team_member_id: int | None = None
    linked_prospect_id: int | None = None
    failed_login_attempts: int = 0
    locked_until: datetime | None = None
    permissions: tuple[str, ...] = ()
    team_ids: tuple[int, ...] = ()
    location_ids: tuple[int, ...] = ()
    acting_agent_code: str | None = None


class UserPublicProfile(BaseModel):
    """Safe API projection excluding password hashes and internal lock state."""

    model_config = ConfigDict(extra="forbid")

    user_id: int
    tenant_id: int | None
    identity_type: IdentityType
    email: str
    display_name: str
    is_active: bool
    email_verified: bool
    permissions: tuple[str, ...] = ()
    team_ids: tuple[int, ...] = ()
    location_ids: tuple[int, ...] = ()
    linked_prospect_id: int | None = None
    linked_team_member_id: int | None = None


class TokenPair(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in_seconds: int


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)
    tenant_id: int | None = Field(default=None, gt=0)
    device_label: str | None = Field(default=None, max_length=120)


class RefreshTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=20, max_length=2000)


class InvitationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    identity_type: IdentityType
    permission_codes: list[str] = Field(default_factory=list, max_length=50)
    expires_in_hours: int = Field(default=72, ge=1, le=336)


class AcceptInvitationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=256)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=200)


class PasswordResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    tenant_id: int | None = Field(default=None, gt=0)


class PasswordResetConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=10, max_length=200)


class AIAgentIdentityConfig(BaseModel):
    """Scoped non-human identity for Agent Savitar or automated workers."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    agent_identity_id: int = Field(gt=0)
    tenant_id: int = Field(gt=0)
    user_id: int = Field(gt=0)
    agent_code: str = Field(min_length=2, max_length=48)
    display_name: str = Field(min_length=1, max_length=120)
    profile_type: str = Field(pattern="^(operations_savitar|customer_assistant|system_worker)$")
    allowed_capabilities: frozenset[str] = Field(default_factory=frozenset)
    max_autonomy_level: int = Field(default=2, ge=1, le=3)
    is_active: bool = True
