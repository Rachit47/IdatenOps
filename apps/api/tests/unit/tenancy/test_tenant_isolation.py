"""Unit tests for tenant isolation, customer self-only scope, FastAPI guards, and SQL migrations."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.auth.auth_security import create_access_token
from idatenops.infrastructure.errors import (
    AuthorizationError,
    TenantIsolationError,
    register_exception_handlers,
)
from idatenops.infrastructure.settings import AppSettings
from idatenops.tenancy.tenant_context import TenantContext, resolve_tenant_context
from idatenops.tenancy.tenant_dependencies import (
    get_tenant_context,
    require_customer_context,
    require_permission,
)

TEST_SECRET = "test-jwt-secret-key-at-least-32-chars-long!!"
REPO_ROOT = Path(__file__).resolve().parents[5]


def _make_actor(
    *,
    user_id: int = 1,
    tenant_id: int | None = 10,
    identity_type: IdentityType = IdentityType.DEALERSHIP_ADMIN,
    permissions: frozenset[str] = frozenset({"leads.read", "proposals.approve"}),
    location_ids: frozenset[int] = frozenset(),
    linked_prospect_id: int | None = None,
) -> AuthenticatedActor:
    return AuthenticatedActor(
        user_id=user_id,
        tenant_id=tenant_id,
        identity_type=identity_type,
        email=f"u{user_id}@test.local",
        display_name=f"User {user_id}",
        permissions=permissions,
        location_ids=location_ids,
        linked_prospect_id=linked_prospect_id,
    )


def test_cross_tenant_header_spoofing_is_denied():
    actor = _make_actor(tenant_id=10)
    with pytest.raises(TenantIsolationError):
        resolve_tenant_context(actor, requested_tenant_id=20)
    ctx = resolve_tenant_context(actor, requested_tenant_id=10)
    assert ctx.tenant_id == 10
    assert ctx.cross_tenant_override is False
    with pytest.raises(TenantIsolationError):
        ctx.assert_record_tenant(99)


def test_platform_admin_can_target_tenant_explicitly():
    pa = _make_actor(user_id=99, tenant_id=None, identity_type=IdentityType.PLATFORM_ADMIN)
    with pytest.raises(TenantIsolationError):
        resolve_tenant_context(pa)
    ctx = resolve_tenant_context(pa, requested_tenant_id=42)
    assert ctx.tenant_id == 42
    assert ctx.cross_tenant_override is True


def test_customer_self_only_and_location_scoping():
    customer = _make_actor(
        user_id=7,
        tenant_id=10,
        identity_type=IdentityType.CUSTOMER,
        permissions=frozenset({"customer.self"}),
        linked_prospect_id=501,
    )
    ctx = resolve_tenant_context(customer)
    ctx.assert_customer_self(7, 501)
    with pytest.raises(AuthorizationError):
        ctx.assert_customer_self(8, 501)
    with pytest.raises(AuthorizationError):
        ctx.assert_customer_self(7, 502)

    scoped_admin = _make_actor(location_ids=frozenset({1, 2}))
    sctx = resolve_tenant_context(scoped_admin)
    sctx.assert_location_access(1)
    with pytest.raises(AuthorizationError):
        sctx.assert_location_access(3)


def test_fastapi_guards_enforce_tenant_permission_and_human_only():
    app = FastAPI()
    app.state.settings = AppSettings(
        app_env="test",
        enable_dev_endpoints=False,
        enable_mcp=False,
        jwt_secret_key=TEST_SECRET,
    )
    register_exception_handlers(app)

    @app.get("/t/leads")
    def list_leads(ctx: Annotated[TenantContext, Depends(require_permission("leads.read"))]):
        return {"tenant_id": ctx.tenant_id}

    @app.post("/t/approve")
    def approve(ctx: Annotated[TenantContext, Depends(require_permission("proposals.approve", human_only=True))]):
        return {"approved_by": ctx.actor.audit_actor_label}

    @app.get("/t/me")
    def customer_me(ctx: Annotated[TenantContext, Depends(require_customer_context)]):
        return {"prospect_id": ctx.actor.linked_prospect_id}

    human = _make_actor(user_id=5, tenant_id=10)
    ai = _make_actor(
        user_id=6,
        tenant_id=10,
        identity_type=IdentityType.AI_AGENT,
        permissions=frozenset({"leads.read"}),
    )
    cust = _make_actor(
        user_id=7,
        tenant_id=10,
        identity_type=IdentityType.CUSTOMER,
        permissions=frozenset({"customer.self"}),
        linked_prospect_id=88,
    )
    human_tok = create_access_token(human, secret_key=TEST_SECRET)
    ai_tok = create_access_token(ai, secret_key=TEST_SECRET)
    cust_tok = create_access_token(cust, secret_key=TEST_SECRET)

    with TestClient(app) as client:
        # Unauthenticated rejected
        assert client.get("/t/leads").status_code == 401
        # Spoofed tenant header rejected
        assert client.get(
            "/t/leads",
            headers={"Authorization": f"Bearer {human_tok}", "X-Tenant-ID": "999"},
        ).status_code == 403
        # Valid tenant succeeds
        assert client.get(
            "/t/leads",
            headers={"Authorization": f"Bearer {human_tok}"},
        ).json() == {"tenant_id": 10}
        # AI agent blocked from human-only approval
        assert client.post(
            "/t/approve",
            headers={"Authorization": f"Bearer {ai_tok}"},
        ).status_code == 403
        # Human approval succeeds
        assert client.post(
            "/t/approve",
            headers={"Authorization": f"Bearer {human_tok}"},
        ).status_code == 200
        # Customer blocked from internal leads, allowed on customer self
        assert client.get(
            "/t/leads",
            headers={"Authorization": f"Bearer {cust_tok}"},
        ).status_code == 403
        assert client.get(
            "/t/me",
            headers={"Authorization": f"Bearer {cust_tok}"},
        ).json() == {"prospect_id": 88}


def test_proposed_migrations_exist_are_non_destructive_and_reversible():
    mig_dir = REPO_ROOT / "db" / "migrations"
    for name in (
        "001_multi_tenant_identity_and_permissions.sql",
        "001_multi_tenant_identity_and_permissions_rollback.sql",
        "002_customer_portal_comms_and_memory.sql",
        "002_customer_portal_comms_and_memory_rollback.sql",
    ):
        path = mig_dir / name
        assert path.exists(), f"Missing {path}"
        assert path.stat().st_size > 200

    for fwd in (
        "001_multi_tenant_identity_and_permissions.sql",
        "002_customer_portal_comms_and_memory.sql",
    ):
        raw_lines = (mig_dir / fwd).read_text(encoding="utf-8").splitlines()
        executable_sql = "\n".join(
            line for line in raw_lines if not line.lstrip().startswith("--")
        ).upper()
        assert "DROP TABLE" not in executable_sql
        assert "TRUNCATE" not in executable_sql
        assert "DELETE FROM" not in executable_sql

    assert (REPO_ROOT / "docs" / "MIGRATION_PROPOSAL.md").exists()
