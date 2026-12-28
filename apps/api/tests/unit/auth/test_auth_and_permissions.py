"""Unit and security tests for 5-identity auth, flexible permissions, and AI separation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from idatenops.auth.auth_models import (
    AIAgentIdentityConfig,
    ActorType,
    IdentityType,
    UserAccountRecord,
)
from idatenops.auth.auth_permissions import (
    HUMAN_ONLY_PERMISSIONS,
    OPTIONAL_PERMISSION_PRESETS,
    effective_permissions,
    validate_permissions_for_identity,
)
from idatenops.auth.auth_security import (
    actor_from_token_payload,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)
from idatenops.auth.auth_service import AuthService, build_actor_from_user, build_ai_agent_actor
from idatenops.infrastructure.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
)

TEST_SECRET = "test-jwt-secret-key-at-least-32-chars-long!!"


class InMemoryAuthRepo:
    def __init__(self) -> None:
        self.users: dict[int, UserAccountRecord] = {}
        self.prospects: dict[int, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.invitations: dict[str, dict] = {}
        self.resets: dict[str, dict] = {}
        self._next_id = 1

    def ensure_customer_prospect(
        self, *, tenant_id: int, email: str, display_name: str
    ) -> int:
        linked_ids = {
            u.linked_prospect_id
            for u in self.users.values()
            if u.linked_prospect_id is not None
        }
        normalized = email.strip().lower()
        for pid, p in sorted(self.prospects.items()):
            if p["tenant_id"] == tenant_id and p["email"].lower() == normalized and pid not in linked_ids:
                return pid
        pid = self._alloc()
        self.prospects[pid] = {
            "prospect_id": pid,
            "tenant_id": tenant_id,
            "email": normalized,
            "display_name": display_name,
        }
        return pid

    def _alloc(self) -> int:
        val = self._next_id
        self._next_id += 1
        return val

    def get_user_by_email(
        self, email: str, *, tenant_id: int | None = None
    ) -> UserAccountRecord | None:
        for u in self.users.values():
            if u.email.lower() == email.lower():
                if tenant_id is not None and u.tenant_id != tenant_id:
                    continue
                return u
        return None

    def get_user_by_id(self, user_id: int) -> UserAccountRecord | None:
        return self.users.get(user_id)

    def create_user(
        self, *, tenant_id, identity_type, email, display_name, password_hash,
        phone_e164=None, linked_prospect_id=None, linked_team_member_id=None,
    ) -> int:
        uid = self._alloc()
        self.users[uid] = UserAccountRecord(
            user_id=uid,
            tenant_id=tenant_id,
            identity_type=identity_type,
            email=email.lower(),
            display_name=display_name,
            password_hash=password_hash,
            linked_prospect_id=linked_prospect_id,
            linked_team_member_id=linked_team_member_id,
        )
        return uid

    def record_login_success(self, user_id: int, *, at_utc: datetime) -> None:
        u = self.users[user_id]
        u.failed_login_attempts = 0
        u.locked_until = None

    def record_login_failure(self, user_id: int, *, attempts: int, locked_until: datetime | None) -> None:
        u = self.users[user_id]
        u.failed_login_attempts = attempts
        u.locked_until = locked_until

    def set_user_active(self, *, tenant_id, user_id: int, is_active: bool) -> bool:
        u = self.users.get(user_id)
        if not u or (tenant_id is not None and u.tenant_id != tenant_id):
            return False
        u.is_active = is_active
        return True

    def update_password_hash(self, user_id: int, password_hash: str) -> None:
        self.users[user_id].password_hash = password_hash

    def store_session(self, *, user_id, tenant_id, refresh_jti_sha256, expires_at, device_label=None) -> None:
        self.sessions[refresh_jti_sha256] = {
            "user_id": user_id,
            "tenant_id": tenant_id,
            "expires_at": expires_at,
            "revoked_at": None,
        }

    def revoke_session_by_jti_hash(self, refresh_jti_sha256: str, *, revoked_at: datetime) -> bool:
        s = self.sessions.get(refresh_jti_sha256)
        if not s or s["revoked_at"] is not None:
            return False
        s["revoked_at"] = revoked_at
        return True

    def is_session_active(self, refresh_jti_sha256: str, *, now_utc: datetime) -> bool:
        s = self.sessions.get(refresh_jti_sha256)
        return bool(s and s["revoked_at"] is None and s["expires_at"] > now_utc)

    def revoke_all_user_sessions(self, user_id: int, *, revoked_at: datetime) -> None:
        for s in self.sessions.values():
            if s["user_id"] == user_id and s["revoked_at"] is None:
                s["revoked_at"] = revoked_at

    def store_invitation(self, *, tenant_id, email, identity_type, permission_codes, token_sha256, invited_by_user_id, expires_at) -> int:
        iid = self._alloc()
        self.invitations[token_sha256] = {
            "invitation_id": iid,
            "tenant_id": tenant_id,
            "email": email,
            "identity_type": identity_type.value,
            "permission_codes": permission_codes,
            "invited_by_user_id": invited_by_user_id,
            "expires_at": expires_at,
            "accepted_at": None,
            "revoked_at": None,
        }
        return iid

    def get_invitation_by_token_hash(self, token_sha256: str):
        return self.invitations.get(token_sha256)

    def mark_invitation_accepted(self, invitation_id: int, *, at_utc: datetime) -> None:
        for inv in self.invitations.values():
            if inv["invitation_id"] == invitation_id:
                inv["accepted_at"] = at_utc

    def store_password_reset(self, *, user_id, token_sha256, expires_at) -> int:
        rid = self._alloc()
        self.resets[token_sha256] = {
            "reset_id": rid,
            "user_id": user_id,
            "expires_at": expires_at,
            "consumed_at": None,
        }
        return rid

    def get_password_reset_by_token_hash(self, token_sha256: str):
        return self.resets.get(token_sha256)

    def mark_password_reset_consumed(self, reset_id: int, *, at_utc: datetime) -> None:
        for r in self.resets.values():
            if r["reset_id"] == reset_id:
                r["consumed_at"] = at_utc

    def grant_permissions(self, *, user_id, permission_codes, granted_by_user_id) -> None:
        u = self.users[user_id]
        u.permissions = tuple(sorted(set(u.permissions) | set(permission_codes)))

    def assign_location(self, *, user_id, location_id) -> None:
        u = self.users[user_id]
        u.location_ids = tuple(sorted(set(u.location_ids) | {location_id}))


def test_minimal_identity_types_have_no_hardcoded_staff_roles():
    values = {i.value for i in IdentityType}
    assert values == {
        "platform_admin",
        "dealership_owner",
        "dealership_admin",
        "customer",
        "ai_agent",
        "system",
    }
    assert "sales_executive" not in values
    assert "sales_manager" not in values
    assert "inventory_manager" not in values


def test_ai_and_system_identities_cannot_receive_human_only_permissions():
    for machine in (IdentityType.AI_AGENT, IdentityType.SYSTEM):
        for perm in HUMAN_ONLY_PERMISSIONS:
            with pytest.raises(ValueError, match="human-only"):
                validate_permissions_for_identity(machine, {perm})


def test_customer_identity_cannot_receive_internal_permissions():
    with pytest.raises(ValueError, match="Customer identity"):
        validate_permissions_for_identity(IdentityType.CUSTOMER, {"leads.read"})
    assert validate_permissions_for_identity(IdentityType.CUSTOMER, {"customer.self"}) == {"customer.self"}


def test_flexible_permission_presets_work_without_fixed_roles():
    perms = effective_permissions(
        IdentityType.DEALERSHIP_ADMIN,
        OPTIONAL_PERMISSION_PRESETS["inventory_operations"],
    )
    assert "inventory.write" in perms
    assert "proposals.approve" in perms


def test_password_hashing_and_strength_checks():
    with pytest.raises(ValueError):
        hash_password("short1")
    with pytest.raises(ValueError):
        hash_password("onlylettersonlyletters")
    with pytest.raises(ValueError):
        hash_password("password123")

    hashed = hash_password("StrongDealership!2026")
    assert hashed != "StrongDealership!2026"
    assert verify_password("StrongDealership!2026", hashed) is True
    assert verify_password("WrongPassword!2026", hashed) is False


def test_jwt_access_and_refresh_type_confusion_rejected():
    user = UserAccountRecord(
        user_id=10,
        tenant_id=2,
        identity_type=IdentityType.DEALERSHIP_OWNER,
        email="owner@dealer.test",
        display_name="Owner",
        password_hash="x",
    )
    actor = build_actor_from_user(user)
    access = create_access_token(actor, secret_key=TEST_SECRET, ttl_minutes=15)
    refresh, _, _ = create_refresh_token(user_id=10, tenant_id=2, secret_key=TEST_SECRET)

    decoded = decode_token(access, secret_key=TEST_SECRET, expected_type="access")
    rebuilt = actor_from_token_payload(decoded)
    assert rebuilt.user_id == 10
    assert rebuilt.tenant_id == 2
    assert rebuilt.actor_type is ActorType.HUMAN

    with pytest.raises(AuthenticationError, match="Unexpected token type"):
        decode_token(refresh, secret_key=TEST_SECRET, expected_type="access")
    with pytest.raises(AuthenticationError, match="Unexpected token type"):
        decode_token(access, secret_key=TEST_SECRET, expected_type="refresh")


def test_auth_service_login_lockout_refresh_rotation_and_logout():
    repo = InMemoryAuthRepo()
    now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    pw_hash = hash_password("ValidOwnerPass#99")
    repo.create_user(
        tenant_id=5,
        identity_type=IdentityType.DEALERSHIP_OWNER,
        email="owner@auto.test",
        display_name="Auto Owner",
        password_hash=pw_hash,
    )
    svc = AuthService(repo, jwt_secret_key=TEST_SECRET, clock=lambda: now)

    # 5 bad attempts trigger lockout
    for _ in range(5):
        with pytest.raises(AuthenticationError):
            svc.login(email="owner@auto.test", password="wrong-password")
    with pytest.raises(AuthenticationError, match="locked"):
        svc.login(email="owner@auto.test", password="ValidOwnerPass#99")

    # After lockout window expires, login succeeds and rotates refresh token
    later = now + timedelta(minutes=20)
    svc_later = AuthService(repo, jwt_secret_key=TEST_SECRET, clock=lambda: later)
    tokens, profile = svc_later.login(email="owner@auto.test", password="ValidOwnerPass#99")
    assert profile.email == "owner@auto.test"

    rotated = svc_later.refresh(refresh_token=tokens.refresh_token)
    assert rotated.refresh_token != tokens.refresh_token

    # Reusing revoked old refresh token fails
    with pytest.raises(AuthenticationError, match="revoked"):
        svc_later.refresh(refresh_token=tokens.refresh_token)

    assert svc_later.logout(refresh_token=rotated.refresh_token) is True
    with pytest.raises(AuthenticationError, match="revoked"):
        svc_later.refresh(refresh_token=rotated.refresh_token)


def test_machine_identity_cannot_login_interactively_and_has_separate_actor():
    repo = InMemoryAuthRepo()
    repo.create_user(
        tenant_id=5,
        identity_type=IdentityType.AI_AGENT,
        email="savitar@agents.idatenops.local",
        display_name="Savitar",
        password_hash=hash_password("MachineOnlySecret#99"),
    )
    svc = AuthService(repo, jwt_secret_key=TEST_SECRET)
    with pytest.raises(AuthorizationError, match="Machine identities"):
        svc.login(email="savitar@agents.idatenops.local", password="MachineOnlySecret#99")

    agent_cfg = AIAgentIdentityConfig(
        agent_identity_id=1,
        tenant_id=5,
        user_id=1,
        agent_code="savitar_ops",
        display_name="Agent Savitar",
        profile_type="operations_savitar",
        allowed_capabilities=frozenset({"leads.investigate"}),
        max_autonomy_level=2,
    )
    agent_actor = build_ai_agent_actor(agent_cfg, requesting_user_id=42)
    assert agent_actor.actor_type is ActorType.AI_AGENT
    assert agent_actor.is_human is False
    assert agent_actor.audit_actor_label == "ai_agent:savitar_ops"
    assert agent_actor.requesting_user_id == 42
    assert not agent_actor.has_permission("proposals.approve")


def test_invitation_and_password_reset_revoke_sessions():
    repo = InMemoryAuthRepo()
    now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    owner_id = repo.create_user(
        tenant_id=9,
        identity_type=IdentityType.DEALERSHIP_OWNER,
        email="owner@t9.test",
        display_name="Owner T9",
        password_hash=hash_password("OwnerStrongPass#1"),
    )
    owner = build_actor_from_user(repo.get_user_by_id(owner_id))
    svc = AuthService(repo, jwt_secret_key=TEST_SECRET, clock=lambda: now)

    _, inv_token = svc.create_invitation(
        inviter=owner,
        tenant_id=9,
        email="admin@t9.test",
        identity_type=IdentityType.DEALERSHIP_ADMIN,
        permission_codes=["leads.read", "inventory.read"],
    )
    profile = svc.accept_invitation(
        token=inv_token, display_name="New Admin", password="AdminStrongPass#2"
    )
    assert profile.tenant_id == 9
    assert profile.identity_type is IdentityType.DEALERSHIP_ADMIN
    # Accepting twice fails
    with pytest.raises(AuthenticationError):
        svc.accept_invitation(token=inv_token, display_name="Dup", password="AdminStrongPass#2")

    tokens, _ = svc.login(email="admin@t9.test", password="AdminStrongPass#2")
    reset_tok = svc.request_password_reset(email="admin@t9.test")
    assert reset_tok is not None
    assert svc.request_password_reset(email="nonexistent@t9.test") is None
    assert hash_token(reset_tok) in repo.resets

    svc.confirm_password_reset(token=reset_tok, new_password="BrandNewAdminPass#3")
    with pytest.raises(AuthenticationError, match="revoked"):
        svc.refresh(refresh_token=tokens.refresh_token)
    tokens2, _ = svc.login(email="admin@t9.test", password="BrandNewAdminPass#3")
    assert tokens2.access_token


def test_accept_customer_invitation_creates_and_links_prospect():
    repo = InMemoryAuthRepo()
    now = datetime.now(timezone.utc)
    owner_id = repo.create_user(
        tenant_id=5,
        identity_type=IdentityType.DEALERSHIP_OWNER,
        email="owner@t5.test",
        display_name="Owner T5",
        password_hash=hash_password("OwnerStrongPass#1"),
    )
    owner = build_actor_from_user(repo.get_user_by_id(owner_id))
    svc = AuthService(repo, jwt_secret_key=TEST_SECRET, clock=lambda: now)

    _, inv_token = svc.create_invitation(
        inviter=owner,
        tenant_id=5,
        email="buyer@t5.test",
        identity_type=IdentityType.CUSTOMER,
        permission_codes=[],
    )
    profile = svc.accept_invitation(
        token=inv_token, display_name="Buyer One", password="BuyerStrongPass#2"
    )
    assert profile.identity_type is IdentityType.CUSTOMER
    assert profile.linked_prospect_id is not None
    assert repo.prospects[profile.linked_prospect_id]["tenant_id"] == 5
    assert repo.prospects[profile.linked_prospect_id]["email"] == "buyer@t5.test"

    tokens, logged_in = svc.login(email="buyer@t5.test", password="BuyerStrongPass#2")
    assert logged_in.linked_prospect_id == profile.linked_prospect_id
    actor = actor_from_token_payload(
        decode_token(tokens.access_token, secret_key=TEST_SECRET)
    )
    assert actor.linked_prospect_id == profile.linked_prospect_id


def test_accept_customer_invitation_reuses_unlinked_prospect_same_tenant_only():
    repo = InMemoryAuthRepo()
    now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    repo.prospects[77] = {
        "prospect_id": 77,
        "tenant_id": 99,
        "email": "existing@buyer.test",
        "display_name": "Other Tenant Buyer",
    }
    repo.prospects[88] = {
        "prospect_id": 88,
        "tenant_id": 5,
        "email": "existing@buyer.test",
        "display_name": "Same Tenant Buyer",
    }
    owner_id = repo.create_user(
        tenant_id=5,
        identity_type=IdentityType.DEALERSHIP_OWNER,
        email="owner@t5.test",
        display_name="Owner T5",
        password_hash=hash_password("OwnerStrongPass#1"),
    )
    owner = build_actor_from_user(repo.get_user_by_id(owner_id))
    svc = AuthService(repo, jwt_secret_key=TEST_SECRET, clock=lambda: now)

    _, inv_token = svc.create_invitation(
        inviter=owner,
        tenant_id=5,
        email="existing@buyer.test",
        identity_type=IdentityType.CUSTOMER,
        permission_codes=[],
    )
    profile = svc.accept_invitation(
        token=inv_token, display_name="Existing Buyer", password="BuyerStrongPass#2"
    )
    assert profile.linked_prospect_id == 88


def test_same_email_isolated_across_tenants_on_login_and_reset():
    repo = InMemoryAuthRepo()
    svc = AuthService(repo, jwt_secret_key=TEST_SECRET)
    repo.create_user(
        tenant_id=10,
        identity_type=IdentityType.CUSTOMER,
        email="buyer@example.com",
        display_name="Buyer A",
        password_hash=hash_password("DealerA-Pass123!"),
    )
    repo.create_user(
        tenant_id=20,
        identity_type=IdentityType.CUSTOMER,
        email="buyer@example.com",
        display_name="Buyer B",
        password_hash=hash_password("DealerB-Pass123!"),
    )

    _, profile_a = svc.login(email="buyer@example.com", password="DealerA-Pass123!", tenant_id=10)
    _, profile_b = svc.login(email="buyer@example.com", password="DealerB-Pass123!", tenant_id=20)
    assert profile_a.tenant_id == 10
    assert profile_b.tenant_id == 20
    assert profile_a.user_id != profile_b.user_id

    with pytest.raises(AuthenticationError):
        svc.login(email="buyer@example.com", password="DealerA-Pass123!", tenant_id=20)

    reset_tok = svc.request_password_reset(email="buyer@example.com", tenant_id=20)
    assert reset_tok is not None
    assert repo.resets[hash_token(reset_tok)]["user_id"] == profile_b.user_id
