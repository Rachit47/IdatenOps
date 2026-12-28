"""Unit tests for DealershipService."""

from __future__ import annotations

import pytest

from idatenops.audit.audit_service import AuditEntryCreate, AuditService
from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.dealerships.dealership_models import (
    DealershipProfile,
    DealershipRegisterRequest,
    DealershipSettingsUpdate,
    RetailLocationCreate,
    TeamCreateRequest,
)
from idatenops.dealerships.dealership_service import DealershipService
from idatenops.infrastructure.errors import ValidationAppError
from idatenops.tenancy.tenant_context import TenantContext


def _ctx(tenant_id: int = 1) -> TenantContext:
    return TenantContext(
        tenant_id=tenant_id,
        actor=AuthenticatedActor(
            user_id=1,
            tenant_id=tenant_id,
            identity_type=IdentityType.DEALERSHIP_OWNER,
            email="owner@dealer.test",
            display_name="Owner",
        ),
    )


def test_dealership_service_validates_official_channels_only():
    class FakeDealerRepo:
        def __init__(self):
            self.settings = {}
            self.tenants = {}

        def create_tenant(self, **kw):
            tid = len(self.tenants) + 1
            self.tenants[tid] = DealershipProfile(
                tenant_id=tid, tenant_code=kw["tenant_code"], display_name=kw["display_name"],
                timezone=kw["timezone"], plan_tier="standard", tenant_status="active",
            )
            return tid

        def get_tenant(self, tenant_id): return self.tenants.get(tenant_id)
        def update_settings(self, *, tenant_id, updates, updated_by_user_id): self.settings[tenant_id] = updates
        def create_location(self, *, tenant_id, payload): return 101
        def list_locations(self, *, tenant_id): return []
        def create_team(self, *, tenant_id, payload): return 201
        def assign_user_to_team(self, *, tenant_id, team_id, user_id): return True
        def list_teams(self, *, tenant_id): return []

    class FakeAuthRepo:
        def get_user_by_email(self, _email): return None
        def create_user(self, **_kw): return 501

    class NoopAuditRepo:
        def insert(self, _entry: AuditEntryCreate) -> int: return 1
        def list_for_tenant(self, **_kw): return []

    svc = DealershipService(FakeDealerRepo(), auth_repo=FakeAuthRepo(), audit_service=AuditService(NoopAuditRepo()))
    tid, oid = svc.register_dealership(
        DealershipRegisterRequest(
            tenant_code="AUTO1",
            display_name="Auto One",
            owner_email="owner@auto1.test",
            owner_display_name="Owner One",
            owner_password="StrongOwnerPass#2026",
        )
    )
    assert tid == 1 and oid == 501

    with pytest.raises(ValidationAppError, match="official channels"):
        svc.update_settings(_ctx(1), DealershipSettingsUpdate(enabled_channels=["unofficial_whatsapp_bot"]))
    svc.update_settings(_ctx(1), DealershipSettingsUpdate(enabled_channels=["whatsapp_business", "email"]))
    assert svc.create_location(
        _ctx(1),
        RetailLocationCreate(location_code="DEL1", location_name="Delhi Hub", city="Delhi", state="DL"),
    ) == 101
    assert svc.create_team(_ctx(1), TeamCreateRequest(team_code="CORE", display_name="Core Ops Team")) == 201


def test_same_owner_email_can_register_multiple_dealerships():
    class FakeDealerRepo:
        def __init__(self):
            self.tenants = {}

        def create_tenant(self, **kw):
            tid = len(self.tenants) + 1
            self.tenants[tid] = DealershipProfile(
                tenant_id=tid, tenant_code=kw["tenant_code"], display_name=kw["display_name"],
                timezone=kw["timezone"], plan_tier="standard", tenant_status="active",
            )
            return tid

        def get_tenant(self, tenant_id): return self.tenants.get(tenant_id)
        def update_settings(self, **_kw): pass
        def create_location(self, **_kw): return 1
        def list_locations(self, **_kw): return []
        def create_team(self, **_kw): return 1
        def assign_user_to_team(self, **_kw): return True
        def list_teams(self, **_kw): return []

    class FakeAuthRepo:
        def __init__(self):
            self.users = []

        def get_user_by_email(self, email, *, tenant_id=None):
            return next((u for u in self.users if u["email"] == email and u["tenant_id"] == tenant_id), None)

        def create_user(self, **kw):
            uid = len(self.users) + 1
            self.users.append({"user_id": uid, **kw})
            return uid

    svc = DealershipService(FakeDealerRepo(), auth_repo=FakeAuthRepo())
    t1, u1 = svc.register_dealership(
        DealershipRegisterRequest(
            tenant_code="DLR1", display_name="Dealer One",
            owner_email="group.owner@example.com", owner_display_name="Owner",
            owner_password="StrongOwnerPass#2026",
        )
    )
    t2, u2 = svc.register_dealership(
        DealershipRegisterRequest(
            tenant_code="DLR2", display_name="Dealer Two",
            owner_email="group.owner@example.com", owner_display_name="Owner",
            owner_password="StrongOwnerPass#2026",
        )
    )
    assert t1 != t2 and u1 != u2


def test_register_dealership_rejects_weak_password_with_validation_error():
    class FakeDealerRepo:
        def create_tenant(self, **_kw): raise AssertionError("Must not create tenant on weak password")
        def get_tenant(self, _tenant_id): return None
        def update_settings(self, **_kw): pass
        def create_location(self, **_kw): return 1
        def list_locations(self, **_kw): return []
        def create_team(self, **_kw): return 1
        def assign_user_to_team(self, **_kw): return True
        def list_teams(self, **_kw): return []

    class FakeAuthRepo:
        def create_user(self, **_kw): raise AssertionError("Must not create user on weak password")

    svc = DealershipService(FakeDealerRepo(), auth_repo=FakeAuthRepo())
    with pytest.raises(ValidationAppError, match="mix letters with digits or symbols"):
        svc.register_dealership(
            DealershipRegisterRequest(
                tenant_code="WEAK1",
                display_name="Weak Password Motors",
                owner_email="weak@example.com",
                owner_display_name="Owner",
                owner_password="allletterspassword",
            )
        )
