"""Targeted regression tests for Phase 2 auth, concurrency, validation, and DB fixes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType, UserAccountRecord
from idatenops.auth.auth_permissions import DEFAULT_PERMISSIONS_BY_IDENTITY
from idatenops.auth.auth_repository import MySQLAuthRepository
from idatenops.auth.auth_security import create_access_token, hash_password, hash_token, validate_password_strength
from idatenops.auth.auth_service import AuthService
from idatenops.follow_ups.follow_up_task_models import TaskStatus
from idatenops.follow_ups.follow_up_task_repository import MySQLFollowUpTaskRepository
from idatenops.infrastructure.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    ValidationAppError,
)
from idatenops.infrastructure.settings import AppSettings
from idatenops.inventory.inventory_repository import MySQLInventoryRepository
from idatenops.knowledge.policy_lifecycle_repository import MySQLPolicyLifecycleRepository
from idatenops.knowledge.policy_lifecycle_service import PolicyStatus
from idatenops.leads.crm_models import LeadStage
from idatenops.leads.crm_repository import MySQLCRMRepository
from idatenops.main import create_app
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.test_drives.booking_lifecycle_models import (
    BookingLifecycleView,
    BookingStatus,
    ConfirmationStatus,
)
from idatenops.test_drives.booking_lifecycle_repository import MySQLBookingLifecycleRepository
from idatenops.test_drives.booking_lifecycle_service import TestDriveLifecycleService
from idatenops.test_drives.test_drive_booking_eligibility import ListingStatus

TEST_SECRET = "test-jwt-secret-key-at-least-32-chars-long!!"
REPO_ROOT = Path(__file__).resolve().parents[5]


def _actor(
    identity_type: IdentityType,
    *,
    user_id: int = 1,
    tenant_id: int = 10,
    location_ids: frozenset[int] = frozenset(),
) -> AuthenticatedActor:
    return AuthenticatedActor(
        user_id=user_id,
        tenant_id=tenant_id,
        identity_type=identity_type,
        email=f"u{user_id}@dealer.test",
        display_name="Actor",
        permissions=DEFAULT_PERMISSIONS_BY_IDENTITY[identity_type],
        location_ids=location_ids,
    )


def test_bcrypt_72_byte_password_rejected_cleanly():
    over_72 = "A1!" * 26  # 78 UTF-8 bytes
    with pytest.raises(ValueError, match="72 UTF-8 bytes"):
        validate_password_strength(over_72)
    with pytest.raises(ValueError, match="72 UTF-8 bytes"):
        hash_password(over_72)


def test_auth_refresh_replay_and_machine_password_reset_blocked():
    now = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    pw_hash = hash_password("StrongPass#2026")
    human = UserAccountRecord(
        user_id=1, tenant_id=10, identity_type=IdentityType.DEALERSHIP_OWNER,
        email="owner@dealer.test", display_name="Owner", password_hash=pw_hash,
    )
    machine = UserAccountRecord(
        user_id=2, tenant_id=10, identity_type=IdentityType.AI_AGENT,
        email="savitar@agents.local", display_name="Savitar", password_hash=pw_hash,
    )

    class RacingRepo:
        def __init__(self):
            self.users = {1: human, 2: machine}
            self.sessions = {}
            self.resets = {}
            self.revoked_all = []

        def get_user_by_email(self, email, *, tenant_id=None):
            return next((u for u in self.users.values() if u.email == email), None)

        def get_user_by_id(self, uid):
            return self.users.get(uid)

        def record_login_success(self, *_a, **_kw):
            pass

        def store_session(self, *, refresh_jti_sha256, **_kw):
            self.sessions[refresh_jti_sha256] = True

        def is_session_active(self, jti_hash, **_kw):
            return jti_hash in self.sessions

        def revoke_session_by_jti_hash(self, _jti_hash, **_kw):
            # Simulate concurrent request winning the atomic revoke race.
            return False

        def store_password_reset(self, *, user_id, token_sha256, expires_at):
            self.resets[token_sha256] = {"reset_id": 1, "user_id": user_id, "expires_at": expires_at, "consumed_at": None}
            return 1

        def get_password_reset_by_token_hash(self, token_hash):
            return self.resets.get(token_hash)

        def mark_password_reset_consumed(self, _reset_id, **_kw):
            return False

        def update_password_hash(self, *_a):
            raise AssertionError("Must not mutate password hash on lost reset race")

        def revoke_all_user_sessions(self, uid, **_kw):
            self.revoked_all.append(uid)

    repo = RacingRepo()
    svc = AuthService(repo, jwt_secret_key=TEST_SECRET, clock=lambda: now)
    tokens, _ = svc.login(email="owner@dealer.test", password="StrongPass#2026")
    with pytest.raises(AuthenticationError, match="revoked"):
        svc.refresh(refresh_token=tokens.refresh_token)

    # Machine account cannot receive a password reset token.
    assert svc.request_password_reset(email="savitar@agents.local") is None

    # Oversized password returns ValidationAppError (422), not raw ValueError (500).
    reset_tok = svc.request_password_reset(email="owner@dealer.test")
    assert reset_tok is not None
    with pytest.raises(ValidationAppError, match="72"):
        svc.confirm_password_reset(token=reset_tok, new_password="A1!" * 26)

    # Concurrent reset consume returning False raises AuthenticationError.
    with pytest.raises(AuthenticationError, match="invalid"):
        svc.confirm_password_reset(token=reset_tok, new_password="AnotherStrongPass#2026")


def test_ambiguous_multi_tenant_email_login_rejected():
    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return [{"user_id": 1}, {"user_id": 2}]

    class FakeSession:
        def execute(self, _stmt, _params):
            return FakeResult()

    with pytest.raises(AuthenticationError, match="Multiple dealership accounts"):
        MySQLAuthRepository(FakeSession()).get_user_by_email("shared@example.com")


def test_update_user_status_hierarchy_and_session_revocation(monkeypatch):
    from idatenops.api.v1 import auth_v1_routes
    from idatenops.infrastructure.database import get_db_session

    revoked_users: list[int] = []
    owner_user = UserAccountRecord(
        user_id=5, tenant_id=10, identity_type=IdentityType.DEALERSHIP_OWNER,
        email="owner@dealer.test", display_name="Owner", password_hash="x",
    )
    staff_user = UserAccountRecord(
        user_id=8, tenant_id=10, identity_type=IdentityType.DEALERSHIP_ADMIN,
        email="staff@dealer.test", display_name="Staff", password_hash="x",
    )

    class FakeRepo:
        def __init__(self, _session):
            pass

        def get_user_by_id(self, uid):
            return {5: owner_user, 8: staff_user}.get(uid)

        def set_user_active(self, **_kw):
            return True

        def revoke_all_user_sessions(self, uid, *, revoked_at):
            revoked_users.append(uid)

    monkeypatch.setattr(auth_v1_routes, "MySQLAuthRepository", FakeRepo)
    app = create_app(
        AppSettings(
            app_env="production",
            enable_dev_endpoints=False,
            enable_mcp=False,
            jwt_secret_key=TEST_SECRET,
            rate_limit_enabled=False,
        )
    )
    app.dependency_overrides[get_db_session] = lambda: SimpleNamespace(commit=lambda: None)

    admin_tok = create_access_token(
        _actor(IdentityType.DEALERSHIP_ADMIN, user_id=2, tenant_id=10), secret_key=TEST_SECRET
    )
    owner_tok = create_access_token(
        _actor(IdentityType.DEALERSHIP_OWNER, user_id=5, tenant_id=10), secret_key=TEST_SECRET
    )

    with TestClient(app) as client:
        # Cannot deactivate self
        assert client.patch(
            "/api/v1/auth/users/5/status",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={"is_active": False},
        ).status_code == 422

        # Admin cannot deactivate owner
        assert client.patch(
            "/api/v1/auth/users/5/status",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"is_active": False},
        ).status_code == 403

        # Owner deactivating staff succeeds and revokes all refresh sessions
        ok = client.patch(
            "/api/v1/auth/users/8/status",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={"is_active": False},
        )
        assert ok.status_code == 200
        assert revoked_users == [8]


def test_inventory_routes_reject_invalid_price_queries_with_422():
    from idatenops.api.v1.inventory_tasks_and_drives_v1_routes import get_inventory_service

    class FakeInvSvc:
        def search_internal(self, *_a):
            return [], 0

        def find_alternatives(self, *_a, **_kw):
            return []

    app = create_app(
        AppSettings(
            app_env="production",
            enable_dev_endpoints=False,
            enable_mcp=False,
            jwt_secret_key=TEST_SECRET,
            rate_limit_enabled=False,
        )
    )
    app.dependency_overrides[get_inventory_service] = lambda: FakeInvSvc()
    tok = create_access_token(_actor(IdentityType.DEALERSHIP_OWNER), secret_key=TEST_SECRET)

    with TestClient(app) as client:
        h = {"Authorization": f"Bearer {tok}"}
        assert client.get("/api/v1/inventory/listings?min_price=-1", headers=h).status_code == 422
        assert client.get("/api/v1/inventory/listings?min_price=500&max_price=100", headers=h).status_code == 422
        assert client.get("/api/v1/inventory/alternatives?max_price=-10", headers=h).status_code == 422


def test_booking_lifecycle_enforces_location_access():
    now = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    booking = BookingLifecycleView(
        test_drive_booking_id=1, tenant_id=10, booking_code="BK-1",
        location_id=2, lead_id=1, listing_id=1, assigned_team_member_id=1,
        test_drive_slot_id=1, booking_status=BookingStatus.SCHEDULED,
        customer_confirmation_status=ConfirmationStatus.NOT_RECORDED,
        slot_ends_at_utc=now + timedelta(hours=1),
    )

    class FakeRepo:
        def get_booking(self, **_kw):
            return booking

    ctx_branch_1 = TenantContext(
        tenant_id=10,
        actor=_actor(IdentityType.DEALERSHIP_ADMIN, location_ids=frozenset({1})),
    )
    with pytest.raises(AuthorizationError):
        TestDriveLifecycleService(FakeRepo()).check_out(ctx_branch_1, booking_id=1, now_utc=now)


def test_mysql_optimistic_status_guards_raise_conflict_on_zero_rowcount():
    class ZeroRowSession:
        def execute(self, stmt, _params):
            assert "AND " in str(stmt)
            return SimpleNamespace(rowcount=0)

    sess = ZeroRowSession()
    with pytest.raises(ConflictError):
        MySQLBookingLifecycleRepository(sess).update_booking_fields(
            tenant_id=10, booking_id=1, updates={"booking_status": "cancelled"},
            expected_status=BookingStatus.SCHEDULED,
        )
    with pytest.raises(ConflictError):
        MySQLPolicyLifecycleRepository(sess).update_policy_status(
            tenant_id=10, policy_document_id=1, new_status=PolicyStatus.APPROVED,
            expected_status=PolicyStatus.DRAFT,
        )
    with pytest.raises(ConflictError):
        MySQLCRMRepository(sess).update_lead_stage(
            tenant_id=10, lead_id=1, new_stage=LeadStage.QUALIFIED,
            closed_at_utc=None, closed_reason=None, expected_stage=LeadStage.NEW,
        )
    with pytest.raises(ConflictError):
        MySQLFollowUpTaskRepository(sess).update_status(
            tenant_id=10, task_id=1, new_status=TaskStatus.COMPLETED,
            expected_status=TaskStatus.OPEN,
        )
    with pytest.raises(ConflictError):
        MySQLInventoryRepository(sess).update_listing_status(
            tenant_id=10, listing_id=1, new_status=ListingStatus.SOLD,
            expected_status=ListingStatus.AVAILABLE,
        )


def test_migration_005_exists_and_is_non_destructive():
    fwd = REPO_ROOT / "db" / "migrations" / "005_phase2_fk_and_index_hardening.sql"
    rb = REPO_ROOT / "db" / "migrations" / "005_phase2_fk_and_index_hardening_rollback.sql"
    assert fwd.exists() and rb.exists()
    sql = "\n".join(
        line for line in fwd.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    ).upper()
    assert "DROP TABLE" not in sql
    assert "TRUNCATE" not in sql
    assert "DELETE FROM" not in sql
    assert "ON DELETE RESTRICT" in sql
