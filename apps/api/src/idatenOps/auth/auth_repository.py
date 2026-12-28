"""SQL-backed repository for users, sessions, invitations, resets, and AI agent identities."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Protocol
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.auth.auth_models import (
    AIAgentIdentityConfig,
    IdentityType,
    UserAccountRecord,
)
from idatenops.infrastructure.errors import AuthenticationError


def _utc_naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _utc_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class AuthRepository(Protocol):
    def get_user_by_email(self, email: str, *, tenant_id: int | None = None) -> UserAccountRecord | None: ...
    def get_user_by_id(self, user_id: int) -> UserAccountRecord | None: ...
    def create_user(
        self,
        *,
        tenant_id: int | None,
        identity_type: IdentityType,
        email: str,
        display_name: str,
        password_hash: str,
        phone_e164: str | None = None,
        linked_prospect_id: int | None = None,
        linked_team_member_id: int | None = None,
    ) -> int: ...
    def record_login_success(self, user_id: int, *, at_utc: datetime) -> None: ...
    def record_login_failure(
        self, user_id: int, *, attempts: int, locked_until: datetime | None
    ) -> None: ...
    def set_user_active(self, *, tenant_id: int | None, user_id: int, is_active: bool) -> bool: ...
    def update_password_hash(self, user_id: int, password_hash: str) -> None: ...
    def store_session(
        self,
        *,
        user_id: int,
        tenant_id: int | None,
        refresh_jti_sha256: str,
        expires_at: datetime,
        device_label: str | None = None,
    ) -> None: ...
    def revoke_session_by_jti_hash(self, refresh_jti_sha256: str, *, revoked_at: datetime) -> bool: ...
    def is_session_active(self, refresh_jti_sha256: str, *, now_utc: datetime) -> bool: ...
    def revoke_all_user_sessions(self, user_id: int, *, revoked_at: datetime) -> None: ...
    def store_invitation(
        self,
        *,
        tenant_id: int,
        email: str,
        identity_type: IdentityType,
        permission_codes: list[str],
        token_sha256: str,
        invited_by_user_id: int,
        expires_at: datetime,
    ) -> int: ...
    def get_invitation_by_token_hash(self, token_sha256: str) -> dict[str, Any] | None: ...
    def mark_invitation_accepted(self, invitation_id: int, *, at_utc: datetime) -> bool | None: ...
    def store_password_reset(
        self, *, user_id: int, token_sha256: str, expires_at: datetime
    ) -> int: ...
    def get_password_reset_by_token_hash(self, token_sha256: str) -> dict[str, Any] | None: ...
    def mark_password_reset_consumed(self, reset_id: int, *, at_utc: datetime) -> bool | None: ...
    def grant_permissions(
        self, *, user_id: int, permission_codes: list[str], granted_by_user_id: int
    ) -> None: ...
    def assign_location(self, *, user_id: int, location_id: int) -> None: ...
    def ensure_customer_prospect(
        self, *, tenant_id: int, email: str, display_name: str
    ) -> int: ...
    def get_ai_agent_identity(
        self, *, tenant_id: int, agent_code: str
    ) -> AIAgentIdentityConfig | None: ...


class MySQLAuthRepository:
    """Parameterized SQLAlchemy repository for MySQL 8 (migrations 001+)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def _hydrate_user(self, row: Any) -> UserAccountRecord:
        uid = int(row["user_id"])
        direct_perms = self._session.execute(
            text("SELECT permission_code FROM user_permission_grants WHERE user_id = :uid"),
            {"uid": uid},
        ).scalars().all()
        set_perms = self._session.execute(
            text(
                """
                SELECT psg.permission_code
                FROM user_permission_sets ups
                JOIN permission_set_grants psg ON psg.permission_set_id = ups.permission_set_id
                WHERE ups.user_id = :uid
                """
            ),
            {"uid": uid},
        ).scalars().all()
        team_ids = self._session.execute(
            text("SELECT team_id FROM team_assignments WHERE user_id = :uid"),
            {"uid": uid},
        ).scalars().all()
        loc_ids = self._session.execute(
            text("SELECT location_id FROM user_location_assignments WHERE user_id = :uid"),
            {"uid": uid},
        ).scalars().all()
        return UserAccountRecord(
            user_id=uid,
            tenant_id=int(row["tenant_id"]) if row["tenant_id"] is not None else None,
            identity_type=IdentityType(row["identity_type"]),
            email=str(row["email"]),
            display_name=str(row["display_name"]),
            password_hash=str(row["password_hash"]),
            is_active=bool(row["is_active"]),
            email_verified=bool(row["email_verified"]),
            mfa_enabled=bool(row["mfa_enabled"]),
            linked_team_member_id=int(row["linked_team_member_id"]) if row["linked_team_member_id"] is not None else None,
            linked_prospect_id=int(row["linked_prospect_id"]) if row["linked_prospect_id"] is not None else None,
            failed_login_attempts=int(row["failed_login_attempts"]),
            locked_until=_utc_aware(row["locked_until"]),
            permissions=tuple(sorted(set(direct_perms) | set(set_perms))),
            team_ids=tuple(sorted(int(t) for t in team_ids)),
            location_ids=tuple(sorted(int(l) for l in loc_ids)),
        )

    def get_user_by_email(self, email: str, *, tenant_id: int | None = None) -> UserAccountRecord | None:
        if tenant_id is not None:
            row = self._session.execute(
                text(
                    "SELECT * FROM user_accounts "
                    "WHERE tenant_scope_key = :scope AND LOWER(email) = LOWER(:email)"
                ),
                {"scope": tenant_id, "email": email.strip()},
            ).mappings().first()
            return self._hydrate_user(row) if row else None
        rows = self._session.execute(
            text(
                "SELECT * FROM user_accounts WHERE LOWER(email) = LOWER(:email) LIMIT 2"
            ),
            {"email": email.strip()},
        ).mappings().all()
        if len(rows) > 1:
            raise AuthenticationError(
                "Multiple dealership accounts match this email. Specify tenant_id.",
                error_code="ambiguous_tenant_email",
            )
        return self._hydrate_user(rows[0]) if rows else None

    def get_user_by_id(self, user_id: int) -> UserAccountRecord | None:
        row = self._session.execute(
            text("SELECT * FROM user_accounts WHERE user_id = :uid"),
            {"uid": user_id},
        ).mappings().first()
        return self._hydrate_user(row) if row else None

    def create_user(
        self,
        *,
        tenant_id: int | None,
        identity_type: IdentityType,
        email: str,
        display_name: str,
        password_hash: str,
        phone_e164: str | None = None,
        linked_prospect_id: int | None = None,
        linked_team_member_id: int | None = None,
    ) -> int:
        res = self._session.execute(
            text(
                """
                INSERT INTO user_accounts (
                    tenant_id, identity_type, email, phone_e164, display_name, password_hash,
                    linked_prospect_id, linked_team_member_id
                ) VALUES (
                    :tenant_id, :identity_type, :email, :phone_e164, :display_name, :password_hash,
                    :linked_prospect_id, :linked_team_member_id
                )
                """
            ),
            {
                "tenant_id": tenant_id,
                "identity_type": identity_type.value,
                "email": email.strip().lower(),
                "phone_e164": phone_e164.strip() if phone_e164 else None,
                "display_name": display_name.strip(),
                "password_hash": password_hash,
                "linked_prospect_id": linked_prospect_id,
                "linked_team_member_id": linked_team_member_id,
            },
        )
        return int(res.lastrowid)

    def record_login_success(self, user_id: int, *, at_utc: datetime) -> None:
        self._session.execute(
            text(
                """
                UPDATE user_accounts
                SET last_login_at = :at_utc, failed_login_attempts = 0, locked_until = NULL
                WHERE user_id = :uid
                """
            ),
            {"uid": user_id, "at_utc": _utc_naive(at_utc)},
        )

    def record_login_failure(
        self, user_id: int, *, attempts: int, locked_until: datetime | None
    ) -> None:
        self._session.execute(
            text(
                """
                UPDATE user_accounts
                SET failed_login_attempts = :attempts, locked_until = :locked_until
                WHERE user_id = :uid
                """
            ),
            {"uid": user_id, "attempts": attempts, "locked_until": _utc_naive(locked_until)},
        )

    def set_user_active(self, *, tenant_id: int | None, user_id: int, is_active: bool) -> bool:
        params: dict[str, Any] = {"uid": user_id, "active": is_active}
        clause = "user_id = :uid"
        if tenant_id is not None:
            clause += " AND tenant_id = :tid"
            params["tid"] = tenant_id
        res = self._session.execute(
            text(f"UPDATE user_accounts SET is_active = :active WHERE {clause}"),
            params,
        )
        return (res.rowcount or 0) > 0

    def update_password_hash(self, user_id: int, password_hash: str) -> None:
        self._session.execute(
            text("UPDATE user_accounts SET password_hash = :ph WHERE user_id = :uid"),
            {"uid": user_id, "ph": password_hash},
        )

    def store_session(
        self,
        *,
        user_id: int,
        tenant_id: int | None,
        refresh_jti_sha256: str,
        expires_at: datetime,
        device_label: str | None = None,
    ) -> None:
        self._session.execute(
            text(
                """
                INSERT INTO user_sessions (
                    user_id, tenant_id, refresh_jti_sha256, device_label, expires_at
                ) VALUES (:uid, :tid, :jti, :device, :exp)
                """
            ),
            {
                "uid": user_id,
                "tid": tenant_id,
                "jti": refresh_jti_sha256,
                "device": device_label,
                "exp": _utc_naive(expires_at),
            },
        )

    def revoke_session_by_jti_hash(self, refresh_jti_sha256: str, *, revoked_at: datetime) -> bool:
        res = self._session.execute(
            text(
                """
                UPDATE user_sessions SET revoked_at = :at_utc
                WHERE refresh_jti_sha256 = :jti AND revoked_at IS NULL
                """
            ),
            {"jti": refresh_jti_sha256, "at_utc": _utc_naive(revoked_at)},
        )
        return (res.rowcount or 0) > 0

    def is_session_active(self, refresh_jti_sha256: str, *, now_utc: datetime) -> bool:
        row = self._session.execute(
            text(
                """
                SELECT session_id FROM user_sessions
                WHERE refresh_jti_sha256 = :jti
                  AND revoked_at IS NULL
                  AND expires_at > :now_utc
                """
            ),
            {"jti": refresh_jti_sha256, "now_utc": _utc_naive(now_utc)},
        ).first()
        return row is not None

    def revoke_all_user_sessions(self, user_id: int, *, revoked_at: datetime) -> None:
        self._session.execute(
            text(
                """
                UPDATE user_sessions SET revoked_at = :at_utc
                WHERE user_id = :uid AND revoked_at IS NULL
                """
            ),
            {"uid": user_id, "at_utc": _utc_naive(revoked_at)},
        )

    def store_invitation(
        self,
        *,
        tenant_id: int,
        email: str,
        identity_type: IdentityType,
        permission_codes: list[str],
        token_sha256: str,
        invited_by_user_id: int,
        expires_at: datetime,
    ) -> int:
        res = self._session.execute(
            text(
                """
                INSERT INTO user_invitations (
                    tenant_id, email, identity_type, permission_codes,
                    token_sha256, invited_by_user_id, expires_at
                ) VALUES (:tid, :email, :idt, :perms, :tok, :inv_by, :exp)
                """
            ),
            {
                "tid": tenant_id,
                "email": email.strip().lower(),
                "idt": identity_type.value,
                "perms": json.dumps(permission_codes),
                "tok": token_sha256,
                "inv_by": invited_by_user_id,
                "exp": _utc_naive(expires_at),
            },
        )
        return int(res.lastrowid)

    def get_invitation_by_token_hash(self, token_sha256: str) -> dict[str, Any] | None:
        row = self._session.execute(
            text("SELECT * FROM user_invitations WHERE token_sha256 = :tok"),
            {"tok": token_sha256},
        ).mappings().first()
        return dict(row) if row else None

    def mark_invitation_accepted(self, invitation_id: int, *, at_utc: datetime) -> bool:
        res = self._session.execute(
            text(
                "UPDATE user_invitations SET accepted_at = :at_utc "
                "WHERE invitation_id = :iid AND accepted_at IS NULL AND revoked_at IS NULL"
            ),
            {"iid": invitation_id, "at_utc": _utc_naive(at_utc)},
        )
        return (res.rowcount or 0) == 1

    def store_password_reset(
        self, *, user_id: int, token_sha256: str, expires_at: datetime
    ) -> int:
        res = self._session.execute(
            text(
                """
                INSERT INTO password_reset_tokens (user_id, token_sha256, expires_at)
                VALUES (:uid, :tok, :exp)
                """
            ),
            {"uid": user_id, "tok": token_sha256, "exp": _utc_naive(expires_at)},
        )
        return int(res.lastrowid)

    def get_password_reset_by_token_hash(self, token_sha256: str) -> dict[str, Any] | None:
        row = self._session.execute(
            text("SELECT * FROM password_reset_tokens WHERE token_sha256 = :tok"),
            {"tok": token_sha256},
        ).mappings().first()
        return dict(row) if row else None

    def mark_password_reset_consumed(self, reset_id: int, *, at_utc: datetime) -> bool:
        res = self._session.execute(
            text(
                "UPDATE password_reset_tokens SET consumed_at = :at_utc "
                "WHERE reset_id = :rid AND consumed_at IS NULL"
            ),
            {"rid": reset_id, "at_utc": _utc_naive(at_utc)},
        )
        return (res.rowcount or 0) == 1

    def grant_permissions(
        self, *, user_id: int, permission_codes: list[str], granted_by_user_id: int
    ) -> None:
        for code in sorted(set(permission_codes)):
            self._session.execute(
                text(
                    """
                    INSERT IGNORE INTO user_permission_grants (user_id, permission_code, granted_by_user_id)
                    VALUES (:uid, :code, :by)
                    """
                ),
                {"uid": user_id, "code": code, "by": granted_by_user_id},
            )

    def assign_location(self, *, user_id: int, location_id: int) -> None:
        self._session.execute(
            text(
                """
                INSERT IGNORE INTO user_location_assignments (user_id, location_id)
                VALUES (:uid, :loc)
                """
            ),
            {"uid": user_id, "loc": location_id},
        )

    def ensure_customer_prospect(
        self, *, tenant_id: int, email: str, display_name: str
    ) -> int:
        """Return an unlinked matching prospect in the tenant, or create one."""
        normalized_email = email.strip().lower()
        existing_id = self._session.execute(
            text(
                """
                SELECT p.prospect_id
                FROM prospects p
                LEFT JOIN user_accounts u ON u.linked_prospect_id = p.prospect_id
                WHERE p.tenant_id = :tid
                  AND LOWER(p.email) = LOWER(:email)
                  AND u.user_id IS NULL
                ORDER BY p.prospect_id ASC
                LIMIT 1
                """
            ),
            {"tid": tenant_id, "email": normalized_email},
        ).scalar_one_or_none()
        if existing_id is not None:
            return int(existing_id)

        city = self._session.execute(
            text("SELECT primary_city FROM tenants WHERE tenant_id = :tid"),
            {"tid": tenant_id},
        ).scalar_one_or_none()
        prospect_city = str(city).strip()[:100] if city and str(city).strip() else "Unspecified"
        prospect_code = f"PROS-{uuid4().hex[:12].upper()}"
        res = self._session.execute(
            text(
                """
                INSERT INTO prospects (
                    tenant_id, prospect_code, display_name, email, city,
                    preferred_contact_channel, contact_permission
                ) VALUES (
                    :tid, :code, :display_name, :email, :city,
                    'unknown', 'unknown'
                )
                """
            ),
            {
                "tid": tenant_id,
                "code": prospect_code,
                "display_name": display_name.strip()[:120],
                "email": normalized_email,
                "city": prospect_city,
            },
        )
        return int(res.lastrowid)

    def get_ai_agent_identity(
        self, *, tenant_id: int, agent_code: str
    ) -> AIAgentIdentityConfig | None:
        row = self._session.execute(
            text(
                """
                SELECT * FROM ai_agent_identities
                WHERE tenant_id = :tid AND agent_code = :code
                """
            ),
            {"tid": tenant_id, "code": agent_code},
        ).mappings().first()
        if row is None:
            return None
        raw_caps = row["allowed_capabilities"]
        caps = json.loads(raw_caps) if isinstance(raw_caps, str) else list(raw_caps)
        return AIAgentIdentityConfig(
            agent_identity_id=int(row["agent_identity_id"]),
            tenant_id=int(row["tenant_id"]),
            user_id=int(row["user_id"]),
            agent_code=str(row["agent_code"]),
            display_name=str(row["display_name"]),
            profile_type=str(row["profile_type"]),
            allowed_capabilities=frozenset(caps),
            max_autonomy_level=int(row["max_autonomy_level"]),
            is_active=bool(row["is_active"]),
        )
