"""Password hashing (bcrypt), JWT token issuing/verification, and opaque token hashing."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import bcrypt
import jwt

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.infrastructure.errors import AuthenticationError

_MIN_PASSWORD_LENGTH = 10
_MAX_BCRYPT_BYTES = 72


def validate_password_strength(password: str) -> None:
    """Enforce baseline password hygiene."""
    if not isinstance(password, str) or len(password) < _MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {_MIN_PASSWORD_LENGTH} characters long.")
    if len(password.encode("utf-8")) > _MAX_BCRYPT_BYTES:
        raise ValueError(f"Password must not exceed {_MAX_BCRYPT_BYTES} UTF-8 bytes.")
    if password.lower() in {"password123", "1234567890", "changeme123", "idatenops123"}:
        raise ValueError("Password is too common; choose a stronger password.")
    if password.isalpha() or password.isdigit():
        raise ValueError("Password must mix letters with digits or symbols.")


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt with a random salt."""
    validate_password_strength(password)
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time bcrypt password verification."""
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def generate_opaque_token() -> tuple[str, str]:
    """Generate a URL-safe opaque token and its SHA-256 hex digest for DB storage."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw_token: str) -> str:
    """Return SHA-256 hex digest so raw reset/invitation/refresh tokens are never stored."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(
    actor: AuthenticatedActor,
    *,
    secret_key: str,
    algorithm: str = "HS256",
    ttl_minutes: int = 30,
    now: datetime | None = None,
) -> str:
    """Issue a signed JWT access token bound to a single verified identity."""
    issued = now or datetime.now(timezone.utc)
    expires = issued + timedelta(minutes=ttl_minutes)
    payload: dict[str, Any] = {
        "sub": str(actor.user_id),
        "typ": "access",
        "jti": str(uuid4()),
        "iat": int(issued.timestamp()),
        "exp": int(expires.timestamp()),
        "idt": actor.identity_type.value,
        "tid": actor.tenant_id,
        "email": actor.email,
        "name": actor.display_name,
        "perms": sorted(actor.permissions),
        "teams": sorted(actor.team_ids),
        "locs": sorted(actor.location_ids),
        "pid": actor.linked_prospect_id,
        "tmid": actor.linked_team_member_id,
        "agent": actor.acting_agent_code,
        "req_uid": actor.requesting_user_id,
    }
    return jwt.encode(payload, secret_key, algorithm=algorithm)


def create_refresh_token(
    *,
    user_id: int,
    tenant_id: int | None,
    secret_key: str,
    algorithm: str = "HS256",
    ttl_days: int = 7,
    now: datetime | None = None,
) -> tuple[str, str, datetime]:
    """Issue a rotating JWT refresh token and return (token, jti_sha256, expires_at)."""
    issued = now or datetime.now(timezone.utc)
    expires = issued + timedelta(days=ttl_days)
    jti = str(uuid4())
    payload = {
        "sub": str(user_id),
        "typ": "refresh",
        "jti": jti,
        "tid": tenant_id,
        "iat": int(issued.timestamp()),
        "exp": int(expires.timestamp()),
    }
    token = jwt.encode(payload, secret_key, algorithm=algorithm)
    return token, hash_token(jti), expires


def decode_token(
    token: str,
    *,
    secret_key: str,
    algorithm: str = "HS256",
    expected_type: str = "access",
) -> dict[str, Any]:
    """Decode and strictly verify a JWT token type, signature, and expiry."""
    try:
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=[algorithm],
            options={"require": ["sub", "exp", "iat", "jti", "typ"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Token has expired.", error_code="token_expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid authentication token.", error_code="token_invalid") from exc

    if payload.get("typ") != expected_type:
        raise AuthenticationError("Unexpected token type.", error_code="token_type_invalid")
    return payload


def actor_from_token_payload(payload: dict[str, Any]) -> AuthenticatedActor:
    """Reconstruct a verified AuthenticatedActor from a decoded access JWT."""
    try:
        return AuthenticatedActor(
            user_id=int(payload["sub"]),
            tenant_id=int(payload["tid"]) if payload.get("tid") is not None else None,
            identity_type=IdentityType(payload["idt"]),
            email=str(payload["email"]),
            display_name=str(payload["name"]),
            permissions=frozenset(payload.get("perms", ())),
            team_ids=frozenset(int(x) for x in payload.get("teams", ())),
            location_ids=frozenset(int(x) for x in payload.get("locs", ())),
            linked_prospect_id=int(payload["pid"]) if payload.get("pid") is not None else None,
            linked_team_member_id=int(payload["tmid"]) if payload.get("tmid") is not None else None,
            acting_agent_code=payload.get("agent"),
            requesting_user_id=int(payload["req_uid"]) if payload.get("req_uid") is not None else None,
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise AuthenticationError("Malformed authentication claims.", error_code="token_claims_invalid") from exc
