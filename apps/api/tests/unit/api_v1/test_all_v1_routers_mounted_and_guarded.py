"""Verify all /api/v1 routers mount cleanly in production and enforce auth/RBAC/human-only guards."""

from __future__ import annotations

from fastapi.testclient import TestClient

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.auth.auth_security import create_access_token
from idatenops.infrastructure.settings import AppSettings
from idatenops.main import create_app
from route_helpers import route_paths

TEST_SECRET = "test-jwt-secret-key-at-least-32-chars-long!!"


def _tok(identity_type: IdentityType, perms: frozenset[str], prospect_id: int | None = None) -> str:
    actor = AuthenticatedActor(
        user_id=7,
        tenant_id=1,
        identity_type=identity_type,
        email="actor@test.local",
        display_name="Actor",
        permissions=perms,
        linked_prospect_id=prospect_id,
    )
    return create_access_token(actor, secret_key=TEST_SECRET)


def _prod_app():
    return create_app(
        AppSettings(
            app_env="production",
            enable_dev_endpoints=False,
            enable_mcp=False,
            jwt_secret_key=TEST_SECRET,
            rate_limit_enabled=False,
        )
    )


def test_all_v1_routes_are_mounted_in_production_and_legacy_routes_are_hidden():
    app = _prod_app()
    paths = route_paths(app)

    expected_v1 = {
        "/api/v1/auth/login",
        "/api/v1/auth/refresh",
        "/api/v1/auth/logout",
        "/api/v1/auth/me",
        "/api/v1/auth/invitations",
        "/api/v1/auth/invitations/accept",
        "/api/v1/auth/password-reset/request",
        "/api/v1/auth/password-reset/confirm",
        "/api/v1/dealerships/register",
        "/api/v1/dealerships/me",
        "/api/v1/locations",
        "/api/v1/teams",
        "/api/v1/prospects",
        "/api/v1/leads",
        "/api/v1/leads/{lead_id}",
        "/api/v1/leads/{lead_id}/stage",
        "/api/v1/leads/{lead_id}/notes",
        "/api/v1/inventory/listings",
        "/api/v1/inventory/alternatives",
        "/api/v1/tasks",
        "/api/v1/tasks/workload",
        "/api/v1/test-drives/slots",
        "/api/v1/test-drives/bookings/{booking_id}/checkout",
        "/api/v1/test-drives/bookings/{booking_id}/return",
        "/api/v1/test-drives/bookings/{booking_id}/complete",
        "/api/v1/test-drives/bookings/{booking_id}/no-show",
        "/api/v1/customer/profile",
        "/api/v1/customer/vehicles",
        "/api/v1/customer/enquiries",
        "/api/v1/customer/support",
        "/api/v1/communications/dispatch",
        "/api/v1/communications/opt-out",
        "/api/v1/policies/versions",
        "/api/v1/policies/{policy_document_id}/status",
        "/api/v1/assistant/memory/{scope}",
        "/api/v1/audit/events",
        "/api/v1/assistant/commands/validate",
        "/api/v1/assistant/voice-command",
        "/api/v1/assistant/runs/{run_uuid}/events",
        "/api/v1/reports/summary",
        "/api/v1/owner/dashboard",
        "/api/v1/owner/workflows",
        "/api/v1/proposals/{proposal_id}/approve",
        "/api/v1/observability/metrics",
    }
    missing = expected_v1 - paths
    assert not missing, f"Missing v1 routes: {sorted(missing)}"

    # Legacy unauthenticated Phase 9 routes remain hidden in production
    assert "/api/action-proposals/{proposal_id}/approve" not in paths
    assert "/api/lead-recovery/overdue" not in paths
    assert "/api/test-drive-bookings" not in paths
    assert "/api/policies" not in paths


def test_v1_protected_routes_block_unauth_customer_and_ai_on_human_only():
    app = _prod_app()
    cust_tok = _tok(IdentityType.CUSTOMER, frozenset({"customer.self"}), prospect_id=99)
    ai_tok = _tok(IdentityType.AI_AGENT, frozenset({"leads.read", "bookings.lifecycle", "policies.manage", "users.manage"}))

    with TestClient(app) as client:
        # Unauthenticated rejected
        for path in ("/api/v1/leads", "/api/v1/inventory/listings", "/api/v1/tasks", "/api/v1/customer/profile", "/api/v1/audit/events"):
            assert client.get(path).status_code == 401

        # Customer blocked from ALL internal endpoints
        for path in ("/api/v1/leads", "/api/v1/inventory/listings", "/api/v1/tasks", "/api/v1/audit/events", "/api/v1/policies/versions"):
            assert client.get(path, headers={"Authorization": f"Bearer {cust_tok}"}).status_code == 403

        # AI agent blocked from human-only operations
        assert client.post(
            "/api/v1/test-drives/bookings/1/no-show",
            headers={"Authorization": f"Bearer {ai_tok}"},
        ).status_code == 403
        assert client.patch(
            "/api/v1/policies/1/status",
            headers={"Authorization": f"Bearer {ai_tok}"},
            json={"status": "approved"},
        ).status_code == 403
        assert client.post(
            "/api/v1/auth/invitations",
            headers={"Authorization": f"Bearer {ai_tok}"},
            json={"email": "x@y.com", "identity_type": "dealership_admin"},
        ).status_code == 403
        assert client.post(
            "/api/v1/test-drives/bookings/1/checkout",
            headers={"Authorization": f"Bearer {ai_tok}"},
        ).status_code == 403
