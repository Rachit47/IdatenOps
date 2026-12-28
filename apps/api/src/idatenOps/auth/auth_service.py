"""Authentication, account lifecycle, and AI-agent identity service."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError

from idatenops.auth.auth_models import (
    AIAgentIdentityConfig,
    AuthenticatedActor,
    IdentityType,
    TokenPair,
    UserAccountRecord,
    UserPublicProfile,
)
from idatenops.auth.auth_permissions import (
    effective_permissions,
    validate_permissions_for_identity,
)
from idatenops.auth.auth_repository import AuthRepository
from idatenops.auth.auth_security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from idatenops.infrastructure.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationAppError,
)

MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15


def build_actor_from_user(user: UserAccountRecord) -> AuthenticatedActor:
    """Build a verified AuthenticatedActor with effective permissions."""
    perms = effective_permissions(user.identity_type, set(user.permissions))
    return AuthenticatedActor(
        user_id=user.user_id,
        tenant_id=user.tenant_id,
        identity_type=user.identity_type,
        email=user.email,
        display_name=user.display_name,
        permissions=perms,
        team_ids=frozenset(user.team_ids),
        location_ids=frozenset(user.location_ids),
        linked_prospect_id=user.linked_prospect_id,
        linked_team_member_id=user.linked_team_member_id,
        acting_agent_code=user.acting_agent_code,
    )


def build_ai_agent_actor(
    agent: AIAgentIdentityConfig,
    *,
    requesting_user_id: int | None = None,
    granted_permissions: set[str] | frozenset[str] = frozenset(),
) -> AuthenticatedActor:
    """Construct a distinct, scoped non-human actor for Agent Savitar / workers.

    AI agents never impersonate a human user and can never obtain human-only
    permissions such as proposals.approve or ai.govern.
    """
    if not agent.is_active:
        raise AuthorizationError("AI agent identity is inactive.", error_code="agent_inactive")
    perms = effective_permissions(IdentityType.AI_AGENT, granted_permissions)
    return AuthenticatedActor(
        user_id=agent.user_id,
        tenant_id=agent.tenant_id,
        identity_type=IdentityType.AI_AGENT,
        email=f"{agent.agent_code}@agents.idatenops.local",
        display_name=agent.display_name,
        permissions=perms,
        acting_agent_code=agent.agent_code,
        requesting_user_id=requesting_user_id,
    )


def to_public_profile(user: UserAccountRecord) -> UserPublicProfile:
    return UserPublicProfile(
        user_id=user.user_id,
        tenant_id=user.tenant_id,
        identity_type=user.identity_type,
        email=user.email,
        display_name=user.display_name,
        is_active=user.is_active,
        email_verified=user.email_verified,
        permissions=tuple(sorted(effective_permissions(user.identity_type, set(user.permissions)))),
        team_ids=user.team_ids,
        location_ids=user.location_ids,
        linked_prospect_id=user.linked_prospect_id,
        linked_team_member_id=user.linked_team_member_id,
    )


class AuthService:
    """Coordinates login, token rotation, logout, invitations, and password reset."""

    def __init__(
        self,
        repo: AuthRepository,
        *,
        jwt_secret_key: str,
        jwt_algorithm: str = "HS256",
        access_ttl_minutes: int = 30,
        refresh_ttl_days: int = 7,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._repo = repo
        self._secret = jwt_secret_key
        self._algorithm = jwt_algorithm
        self._access_ttl_minutes = access_ttl_minutes
        self._refresh_ttl_days = refresh_ttl_days
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _issue_pair(
        self,
        user: UserAccountRecord,
        *,
        now: datetime,
        device_label: str | None = None,
    ) -> TokenPair:
        actor = build_actor_from_user(user)
        access = create_access_token(
            actor,
            secret_key=self._secret,
            algorithm=self._algorithm,
            ttl_minutes=self._access_ttl_minutes,
            now=now,
        )
        refresh, jti_hash, refresh_exp = create_refresh_token(
            user_id=user.user_id,
            tenant_id=user.tenant_id,
            secret_key=self._secret,
            algorithm=self._algorithm,
            ttl_days=self._refresh_ttl_days,
            now=now,
        )
        self._repo.store_session(
            user_id=user.user_id,
            tenant_id=user.tenant_id,
            refresh_jti_sha256=jti_hash,
            expires_at=refresh_exp,
            device_label=device_label,
        )
        return TokenPair(
            access_token=access,
            refresh_token=refresh,
            expires_in_seconds=self._access_ttl_minutes * 60,
        )

    def login(
        self,
        *,
        email: str,
        password: str,
        tenant_id: int | None = None,
        device_label: str | None = None,
    ) -> tuple[TokenPair, UserPublicProfile]:
        now = self._clock()
        user = self._repo.get_user_by_email(email.strip().lower(), tenant_id=tenant_id)
        if user is None or not user.is_active:
            raise AuthenticationError("Invalid email or password.", error_code="invalid_credentials")
        if user.identity_type in {IdentityType.AI_AGENT, IdentityType.SYSTEM}:
            raise AuthorizationError(
                "Machine identities cannot log in with interactive credentials.",
                error_code="machine_login_forbidden",
            )
        if user.locked_until is not None and user.locked_until > now:
            raise AuthenticationError(
                "Account temporarily locked due to repeated failed attempts.",
                error_code="account_locked",
            )
        if not verify_password(password, user.password_hash):
            attempts = user.failed_login_attempts + 1
            lock_until = (
                now + timedelta(minutes=LOCKOUT_MINUTES)
                if attempts >= MAX_FAILED_LOGINS
                else None
            )
            self._repo.record_login_failure(
                user.user_id, attempts=attempts, locked_until=lock_until
            )
            raise AuthenticationError("Invalid email or password.", error_code="invalid_credentials")

        self._repo.record_login_success(user.user_id, at_utc=now)
        return self._issue_pair(user, now=now, device_label=device_label), to_public_profile(user)

    def refresh(self, *, refresh_token: str) -> TokenPair:
        now = self._clock()
        payload = decode_token(
            refresh_token,
            secret_key=self._secret,
            algorithm=self._algorithm,
            expected_type="refresh",
        )
        jti_hash = hash_token(str(payload["jti"]))
        if not self._repo.is_session_active(jti_hash, now_utc=now):
            raise AuthenticationError("Session has been revoked or expired.", error_code="session_revoked")

        user = self._repo.get_user_by_id(int(payload["sub"]))
        if user is None or not user.is_active:
            raise AuthenticationError("User account is inactive.", error_code="account_inactive")

        # Rotate atomically: refuse issuing a new pair if another concurrent
        # request already revoked this refresh token.
        if not self._repo.revoke_session_by_jti_hash(jti_hash, revoked_at=now):
            raise AuthenticationError("Session has been revoked or expired.", error_code="session_revoked")
        return self._issue_pair(user, now=now)

    def logout(self, *, refresh_token: str) -> bool:
        now = self._clock()
        payload = decode_token(
            refresh_token,
            secret_key=self._secret,
            algorithm=self._algorithm,
            expected_type="refresh",
        )
        jti_hash = hash_token(str(payload["jti"]))
        return self._repo.revoke_session_by_jti_hash(jti_hash, revoked_at=now)

    def create_invitation(
        self,
        *,
        inviter: AuthenticatedActor,
        tenant_id: int,
        email: str,
        identity_type: IdentityType,
        permission_codes: list[str],
        expires_in_hours: int = 72,
    ) -> tuple[int, str]:
        if identity_type not in {
            IdentityType.DEALERSHIP_OWNER,
            IdentityType.DEALERSHIP_ADMIN,
            IdentityType.CUSTOMER,
        }:
            raise ValidationAppError("Invitations are limited to owner, admin, or customer identities.")
        if identity_type is IdentityType.DEALERSHIP_OWNER and inviter.identity_type not in {
            IdentityType.PLATFORM_ADMIN,
            IdentityType.DEALERSHIP_OWNER,
        }:
            raise AuthorizationError("Only platform admin or dealership owner can invite an owner.")

        requested_perms = set(permission_codes)
        if not inviter.is_platform_admin and "platform.manage" in requested_perms:
            raise AuthorizationError("Only platform admin can grant platform.manage permission.")

        try:
            validated_perms = sorted(validate_permissions_for_identity(identity_type, requested_perms))
        except ValueError as exc:
            raise ValidationAppError(str(exc)) from exc

        if not inviter.is_platform_admin:
            excess_perms = requested_perms - inviter.permissions
            if excess_perms:
                raise AuthorizationError(
                    "Cannot grant permissions you do not hold.",
                    details={"missing_permissions": sorted(excess_perms)},
                )
        raw_token, token_digest = generate_opaque_token()
        expires_at = self._clock() + timedelta(hours=expires_in_hours)
        invitation_id = self._repo.store_invitation(
            tenant_id=tenant_id,
            email=email.strip().lower(),
            identity_type=identity_type,
            permission_codes=validated_perms,
            token_sha256=token_digest,
            invited_by_user_id=inviter.user_id,
            expires_at=expires_at,
        )
        return invitation_id, raw_token

    def accept_invitation(
        self, *, token: str, display_name: str, password: str
    ) -> UserPublicProfile:
        now = self._clock()
        inv = self._repo.get_invitation_by_token_hash(hash_token(token))
        if inv is None or inv.get("accepted_at") is not None or inv.get("revoked_at") is not None:
            raise AuthenticationError("Invitation is invalid or already used.", error_code="invitation_invalid")
        exp = inv["expires_at"]
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= now:
            raise AuthenticationError("Invitation has expired.", error_code="invitation_expired")

        email = str(inv["email"]).lower()
        inv_tenant_id = int(inv["tenant_id"])
        if self._repo.get_user_by_email(email, tenant_id=inv_tenant_id) is not None:
            raise ConflictError("An account with this email already exists in this dealership.")

        identity_type = IdentityType(inv["identity_type"])
        try:
            pw_hash = hash_password(password)
        except ValueError as exc:
            raise ValidationAppError(str(exc)) from exc
        if self._repo.mark_invitation_accepted(int(inv["invitation_id"]), at_utc=now) is False:
            raise AuthenticationError("Invitation is invalid or already used.", error_code="invitation_invalid")
        linked_prospect_id: int | None = None
        if identity_type is IdentityType.CUSTOMER:
            linked_prospect_id = self._repo.ensure_customer_prospect(
                tenant_id=inv_tenant_id,
                email=email,
                display_name=display_name,
            )
        try:
            user_id = self._repo.create_user(
                tenant_id=inv_tenant_id,
                identity_type=identity_type,
                email=email,
                display_name=display_name,
                password_hash=pw_hash,
                linked_prospect_id=linked_prospect_id,
            )
        except IntegrityError as exc:
            raise ConflictError("An account with this email already exists in this dealership.") from exc
        raw_perms = inv.get("permission_codes")
        perms = json.loads(raw_perms) if isinstance(raw_perms, str) else list(raw_perms or [])
        if perms:
            try:
                validated_perms = list(validate_permissions_for_identity(identity_type, set(perms)))
            except ValueError as exc:
                raise ValidationAppError(str(exc)) from exc
            self._repo.grant_permissions(
                user_id=user_id,
                permission_codes=validated_perms,
                granted_by_user_id=int(inv["invited_by_user_id"]),
            )
        created = self._repo.get_user_by_id(user_id)
        if created is None:
            raise NotFoundError("Created user could not be loaded.")
        return to_public_profile(created)

    def request_password_reset(
        self, *, email: str, tenant_id: int | None = None
    ) -> str | None:
        """Return a reset token if account exists; caller must NOT reveal existence to client."""
        user = self._repo.get_user_by_email(email.strip().lower(), tenant_id=tenant_id)
        if (
            user is None
            or not user.is_active
            or user.identity_type in {IdentityType.AI_AGENT, IdentityType.SYSTEM}
        ):
            return None
        raw_token, digest = generate_opaque_token()
        expires = self._clock() + timedelta(minutes=30)
        self._repo.store_password_reset(user_id=user.user_id, token_sha256=digest, expires_at=expires)
        return raw_token

    def confirm_password_reset(self, *, token: str, new_password: str) -> None:
        now = self._clock()
        row = self._repo.get_password_reset_by_token_hash(hash_token(token))
        if row is None or row.get("consumed_at") is not None:
            raise AuthenticationError("Password reset token is invalid.", error_code="reset_token_invalid")
        exp = row["expires_at"]
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= now:
            raise AuthenticationError("Password reset token has expired.", error_code="reset_token_expired")
        user_id = int(row["user_id"])
        user = self._repo.get_user_by_id(user_id)
        if (
            user is None
            or not user.is_active
            or user.identity_type in {IdentityType.AI_AGENT, IdentityType.SYSTEM}
        ):
            raise AuthenticationError("Password reset token is invalid.", error_code="reset_token_invalid")
        try:
            pw_hash = hash_password(new_password)
        except ValueError as exc:
            raise ValidationAppError(str(exc)) from exc
        if self._repo.mark_password_reset_consumed(int(row["reset_id"]), at_utc=now) is False:
            raise AuthenticationError("Password reset token is invalid.", error_code="reset_token_invalid")
        self._repo.update_password_hash(user_id, pw_hash)
        self._repo.revoke_all_user_sessions(user_id, revoked_at=now)
