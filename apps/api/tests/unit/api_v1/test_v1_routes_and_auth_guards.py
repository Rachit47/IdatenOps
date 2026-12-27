"""API tests for authenticated, tenant-scoped /api/v1 routers."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from idatenops.api.v1.owner_and_reports_v1_routes import (
    get_approval_service,
    get_owner_service,
    get_reports_service,
)
from idatenops.owner.owner_command_centre_service import OwnerCommandCentreService
from idatenops.assistant.assistant_event_stream import AssistantEventBus, AssistantStreamEventType
from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.auth.auth_security import create_access_token
from idatenops.infrastructure.settings import AppSettings
from idatenops.main import create_app
from idatenops.reports.business_reports_models import InventoryAgeingBuckets
from idatenops.reports.business_reports_service import BusinessReportsService

TEST_SECRET = "test-jwt-secret-key-at-least-32-chars-long!!"


def _tok(
    *,
    user_id: int = 1,
    tenant_id: int = 10,
    identity_type: IdentityType = IdentityType.DEALERSHIP_OWNER,
    permissions: frozenset[str] = frozenset({
        "ai.invoke", "ai.govern", "owner.dashboard", "reports.read",
        "proposals.approve", "observability.read",
    }),
) -> str:
    actor = AuthenticatedActor(
        user_id=user_id,
        tenant_id=tenant_id,
        identity_type=identity_type,
        email=f"u{user_id}@dealer.test",
        display_name="Test Actor",
        permissions=permissions,
    )
    return create_access_token(actor, secret_key=TEST_SECRET)


def _build_app():
    app = create_app(
        AppSettings(
            app_env="production",  # Prove /api/v1 works cleanly even in production mode!
            enable_dev_endpoints=False,
            enable_mcp=False,
            jwt_secret_key=TEST_SECRET,
            rate_limit_enabled=False,
        )
    )

    class FakeReportsRepo:
        def fetch_raw_metrics(self, *, tenant_id, now_utc):
            return {
                "total_leads": 4, "new_leads": 1, "overdue_leads": 1, "won_leads": 1,
                "total_tasks": 2, "completed_tasks": 1, "test_drives_booked": 2,
                "test_drives_completed": 1, "stock_available": 3, "stock_reserved": 0,
                "stock_sold": 1, "stock_withdrawn": 0, "pending_proposals": 1,
                "inventory_ageing": InventoryAgeingBuckets(
                    days_0_to_30=2, days_31_to_60=1, days_61_to_90=0, days_over_90=0
                ),
            }

    captured = {}

    class FakeApprovalService:
        def decide(
            self,
            *,
            proposal_id,
            decision,
            actor_label,
            decided_by_user_id=None,
            tenant_id=None,
            decision_note=None,
        ):
            captured["actor_label"] = actor_label
            captured["decided_by_user_id"] = decided_by_user_id
            captured["tenant_id"] = tenant_id
            return SimpleNamespace(
                proposal_id=proposal_id,
                proposal_status="approved" if decision == "approve" else "rejected",
                action_type="create_follow_up_task",
                business_record_type="follow_up_task",
                business_record_id=99,
                reason_code=None,
                replayed=False,
            )

    reports_svc = BusinessReportsService(FakeReportsRepo())
    app.dependency_overrides[get_reports_service] = lambda: reports_svc
    app.dependency_overrides[get_owner_service] = lambda: OwnerCommandCentreService(reports_service=reports_svc)
    app.dependency_overrides[get_approval_service] = lambda: FakeApprovalService()
    return app, captured


def test_v1_routes_enforce_auth_human_only_and_verified_actor_label():
    app, captured = _build_app()
    owner_tok = _tok(user_id=42, tenant_id=10, identity_type=IdentityType.DEALERSHIP_OWNER)
    ai_tok = _tok(
        user_id=50, tenant_id=10, identity_type=IdentityType.AI_AGENT,
        permissions=frozenset({"ai.invoke", "reports.read"}),
    )
    cust_tok = _tok(
        user_id=60, tenant_id=10, identity_type=IdentityType.CUSTOMER,
        permissions=frozenset({"customer.self"}),
    )

    with TestClient(app) as client:
        # Unauthenticated blocked
        assert client.get("/api/v1/reports/summary").status_code == 401
        assert client.post("/api/v1/proposals/1/approve", json={}).status_code == 401

        # Customer blocked from internal BI & voice
        assert client.get("/api/v1/reports/summary", headers={"Authorization": f"Bearer {cust_tok}"}).status_code == 403
        assert client.post(
            "/api/v1/assistant/voice-command",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"transcript": "overdue leads"},
        ).status_code == 403

        # AI agent blocked from human-only proposal approval & workflow governance
        assert client.post(
            "/api/v1/proposals/1/approve",
            headers={"Authorization": f"Bearer {ai_tok}"},
            json={},
        ).status_code == 403
        assert client.put(
            "/api/v1/owner/workflows/lead_recovery",
            headers={"Authorization": f"Bearer {ai_tok}"},
            json={"autonomy_level": 1, "control_state": "active"},
        ).status_code == 403

        # Verified owner succeeds; actor_label is NOT hardcoded 'local_operator'!
        appr = client.post(
            "/api/v1/proposals/12/approve",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={"decision_note": "Checked evidence"},
        )
        assert appr.status_code == 200
        assert captured["decided_by_user_id"] == 42
        assert captured["tenant_id"] == 10
        assert appr.json()["decided_by"] == "dealership_owner:42"
        assert captured["actor_label"] == "dealership_owner:42"

        # Deterministic BI & owner dashboard
        rep = client.get("/api/v1/reports/summary", headers={"Authorization": f"Bearer {owner_tok}"})
        assert rep.status_code == 200 and rep.json()["lead_conversion_rate"] == 0.25

        dash = client.get("/api/v1/owner/dashboard", headers={"Authorization": f"Bearer {owner_tok}"})
        assert dash.status_code == 200 and len(dash.json()["automation_controls"]) == 13

        # Observability metrics: global process metrics restricted to PLATFORM_ADMIN
        obs_owner = client.get("/api/v1/observability/metrics", headers={"Authorization": f"Bearer {owner_tok}"})
        assert obs_owner.status_code == 403
        platform_tok = _tok(
            user_id=1, tenant_id=10, identity_type=IdentityType.PLATFORM_ADMIN,
            permissions=frozenset({"platform.manage", "observability.read"}),
        )
        obs = client.get("/api/v1/observability/metrics", headers={"Authorization": f"Bearer {platform_tok}"})
        assert obs.status_code == 200 and "latencies_ms" in obs.json()


def test_v1_assistant_voice_command_validation_and_sse_tenant_isolation():
    app, _ = _build_app()
    bus = AssistantEventBus()
    bus.emit(
        tenant_id=10, run_uuid="run-t10-001",
        event_type=AssistantStreamEventType.RUN_STARTED,
        summary="Started tenant 10 run",
    )
    app.state.assistant_event_bus = bus

    t10_tok = _tok(user_id=1, tenant_id=10)
    t20_tok = _tok(user_id=2, tenant_id=20)

    with TestClient(app) as client:
        # Allowed UI command
        ok = client.post(
            "/api/v1/assistant/commands/validate",
            headers={"Authorization": f"Bearer {t10_tok}"},
            json={"command": "OPEN_DASHBOARD", "dashboard": "owner_command_centre"},
        )
        assert ok.status_code == 200

        # Unsafe command blocked
        bad = client.post(
            "/api/v1/assistant/commands/validate",
            headers={"Authorization": f"Bearer {t10_tok}"},
            json={"command": "SEARCH_LEADS", "query_text": "DROP TABLE sales_leads"},
        )
        assert bad.status_code == 422

        # Hinglish voice command works
        voice = client.post(
            "/api/v1/assistant/voice-command",
            headers={"Authorization": f"Bearer {t10_tok}"},
            json={"transcript": "SUV dekhne wale customers dikhao jinhone test drive book nahi ki", "language": "hinglish"},
        )
        assert voice.status_code == 200
        assert voice.json()["recognized_intent"] == "search_leads_suv_without_test_drive"

        # SSE stream returns tenant 10 event only to tenant 10 (empty for tenant 20)
        s10 = client.get(
            "/api/v1/assistant/runs/run-t10-001/events",
            headers={"Authorization": f"Bearer {t10_tok}"},
        )
        assert s10.status_code == 200
        assert "event: run_started" in s10.text
        assert "Started tenant 10 run" in s10.text

        s20 = client.get(
            "/api/v1/assistant/runs/run-t10-001/events",
            headers={"Authorization": f"Bearer {t20_tok}"},
        )
        assert s20.status_code == 200
        assert "Started tenant 10 run" not in s20.text
