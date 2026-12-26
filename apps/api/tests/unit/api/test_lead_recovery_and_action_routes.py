from __future__ import annotations


from datetime import datetime
from unittest.mock import Mock
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from idatenops.infrastructure.database import get_db_session
from idatenops.main import app
from idatenops.infrastructure.settings import AppSettings
from idatenops.main import create_app
from fastapi import FastAPI
from idatenops.api import action_routes
from idatenops.api.local_access import require_local_request
from idatenops.actions.approval_service import DatabaseOperationFailed, DecisionResult
from types import SimpleNamespace
from idatenops.knowledge.dependencies import get_policy_knowledge_runtime

# --- From test_lead_recovery_api.py ---

def test_overdue_leads_endpoint_returns_json_summaries() -> None:
    # Arrange: prepare a demo database session and one sample row.
    demo_session = Mock(spec=Session)

    demo_session.execute.return_value.mappings.return_value.all.return_value = [
        {
            "lead_id": 101,
            "lead_code": "LEAD-101",
            "stage": "qualified",
            "location_id": 10,
            "next_follow_up_at_utc": datetime(
                2026, 10, 22, 10, 0
            ),
            "prospect_name": "Rajkumar Hirani",
            "prospect_city": "Delhi",
            "contact_permission": "permitted",
            "assigned_team_member_id": 7,
            "assigned_salesperson_name": "Neha Sharma",
        }
    ]

    def override_database_session():
        yield demo_session

    app.dependency_overrides[get_db_session] = override_database_session

    try:
        # Act: send a real HTTP request through FastAPI.
        client = TestClient(app)
        response = client.get(
            "/api/v1/lead-recovery/overdue?limit=25"
        )
    finally:
        # Always remove the test override.
        app.dependency_overrides.pop(get_db_session, None)

    # Assert: check the response.
    assert response.status_code == 200

    result = response.json()

    assert len(result) == 1
    assert result[0]["lead_code"] == "LEAD-101"
    assert result[0]["prospect_name"] == "Rajkumar Hirani"
    assert result[0]["contact_permission"] == "permitted"
    assert result[0]["assigned_salesperson_name"] == "Neha Sharma"
    assert result[0]["next_follow_up_at_utc"].endswith(("+00:00", "Z"))


# --- From test_lead_recovery_routes.py ---

def test_lead_recovery_routes_are_mounted_only_outside_production():
    local_app = create_app(
        AppSettings(app_env="local", enable_dev_endpoints=False, enable_mcp=False)
    )
    production_app = create_app(
        AppSettings(app_env="production", enable_dev_endpoints=False, enable_mcp=False)
    )

    from route_helpers import route_paths

    local_paths = route_paths(local_app)
    production_paths = route_paths(production_app)

    assert "/api/lead-recovery/overdue" in local_paths
    assert "/api/lead-recovery/leads/{lead_id}/investigations" in local_paths
    assert "/api/lead-recovery/runs/{run_uuid}/resume" in local_paths
    assert "/api/lead-recovery/overdue" not in production_paths


def test_investigation_route_fails_closed_when_mcp_is_disabled():
    app = create_app(
        AppSettings(app_env="local", enable_dev_endpoints=False, enable_mcp=False)
    )

    with TestClient(app, client=("127.0.0.1", 51000)) as client:
        response = client.post(
            "/api/lead-recovery/leads/77/investigations",
            json={},
            headers={"host": "127.0.0.1"},
        )

    assert response.status_code == 503
    assert "MCP endpoint" in response.json()["detail"]


def test_resume_route_fails_closed_when_mcp_is_disabled():
    app = create_app(
        AppSettings(app_env="local", enable_dev_endpoints=False, enable_mcp=False)
    )

    with TestClient(app, client=("127.0.0.1", 51000)) as client:
        response = client.post(
            "/api/lead-recovery/runs/1b2c3d4e-5f60-4a70-8b90-123456789abc/resume",
            headers={"host": "127.0.0.1"},
        )

    assert response.status_code == 503
    assert "MCP endpoint" in response.json()["detail"]


def test_investigation_api_wires_graph_runtime_and_returns_only_safe_summary(monkeypatch):
    import sys
    from contextlib import asynccontextmanager
    from types import ModuleType, SimpleNamespace
    from uuid import UUID

    import idatenops.agent.runtime as runtime_module
    import idatenops.main as main_module

    calls = []

    class FakeMCPServer:
        class SessionManager:
            @asynccontextmanager
            async def run(self):
                yield

        session_manager = SessionManager()

        def streamable_http_app(self, *, streamable_http_path):
            from fastapi import FastAPI
            assert streamable_http_path == "/"
            return FastAPI()

    class FakeSavitarRuntime:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            calls.append("closed")

        async def run_lead(self, *, lead_id, run_uuid):
            calls.append(("run", lead_id, run_uuid))
            return SimpleNamespace(
                run_uuid=run_uuid or "1b2c3d4e-5f60-4a70-8b90-123456789abc",
                state={
                    "status": "completed",
                    "intent": "test_drive",
                    "proposal_status": "draft_ready",
                    "proposal_reason_code": None,
                    "action_proposal_id": 1201,
                    "activity_references": [{"activity_id": 701}],
                    "tool_calls": 1,
                    "model_calls": 1,
                    "error_codes": [],
                    "untrusted_text": "must not be returned",
                },
            )

    async def fake_open_runtime(*, graph_builder):
        graph = graph_builder(object())
        calls.append(("graph-built", graph))
        return FakeSavitarRuntime()

    monkeypatch.setattr(runtime_module, "open_savitar_runtime", fake_open_runtime)
    monkeypatch.setattr(
        main_module,
        "build_mcp_server",
        lambda: FakeMCPServer(),
    )

    composition_module = ModuleType("idatenops.agent.composition")
    composition_module.build_proposal_graph_dependencies = lambda **kwargs: "proposal-deps"
    monkeypatch.setitem(sys.modules, "idatenops.agent.composition", composition_module)

    workflow_module = ModuleType("idatenops.agent.workflow")
    workflow_module.create_activity_investigation_graph = lambda **kwargs: {
        "checkpointer": kwargs["checkpointer"],
        "transport": kwargs["tool_transport"],
        "dependencies": kwargs["proposal_dependencies"],
    }
    monkeypatch.setitem(sys.modules, "idatenops.agent.workflow", workflow_module)

    import idatenops.knowledge.dependencies as knowledge_dependencies
    monkeypatch.setattr(
        knowledge_dependencies,
        "get_policy_knowledge_runtime",
        lambda request: "policy-runtime",
    )

    app = create_app(
        AppSettings(app_env="local", enable_dev_endpoints=False, enable_mcp=True)
    )
    with TestClient(app, client=("127.0.0.1", 51000)) as client:
        response = client.post(
            "/api/lead-recovery/leads/77/investigations",
            json={"run_uuid": "1b2c3d4e-5f60-4a70-8b90-123456789abc"},
            headers={"host": "127.0.0.1"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "completed"
    assert payload["proposal_status"] == "draft_ready"
    assert payload["action_proposal_id"] == 1201
    assert payload["activity_count"] == 1
    assert "untrusted_text" not in payload
    assert calls[0] == ("graph-built", {
        "checkpointer": calls[0][1]["checkpointer"],
        "transport": "mcp",
        "dependencies": "proposal-deps",
    })
    assert calls[1] == ("run", 77, "1b2c3d4e-5f60-4a70-8b90-123456789abc")
    assert calls[-1] == "closed"


def test_overdue_lead_api_uses_the_lead_service_and_returns_typed_rows():
    from datetime import datetime

    from idatenops.infrastructure.database import get_db_session

    class FakeMappings:
        def all(self):
            return [{
                "lead_id": 77,
                "lead_code": "LD-0077",
                "stage": "contacted",
                "location_id": 3,
                "next_follow_up_at_utc": datetime(2026, 11, 1, 8, 0),
                "prospect_name": "Demo Buyer",
                "prospect_city": "Kanpur",
                "contact_permission": "permitted",
                "assigned_team_member_id": 9,
                "assigned_salesperson_name": "Demo Salesperson",
            }]

    class FakeResult:
        def mappings(self):
            return FakeMappings()

    class FakeSession:
        def execute(self, statement, parameters):
            assert parameters["limit"] == 25
            return FakeResult()

    def fake_session():
        yield FakeSession()

    app = create_app(
        AppSettings(app_env="local", enable_dev_endpoints=False, enable_mcp=False)
    )
    app.dependency_overrides[get_db_session] = fake_session

    with TestClient(app, client=("127.0.0.1", 51000)) as client:
        response = client.get(
            "/api/lead-recovery/overdue?limit=25",
            headers={"host": "127.0.0.1"},
        )

    assert response.status_code == 200
    assert response.json()[0]["lead_id"] == 77
    assert response.json()[0]["contact_permission"] == "permitted"


def test_overdue_lead_api_rejects_limit_above_service_cap():
    from idatenops.infrastructure.database import get_db_session

    app = create_app(
        AppSettings(app_env="local", enable_dev_endpoints=False, enable_mcp=False)
    )

    def fake_session():
        yield object()

    app.dependency_overrides[get_db_session] = fake_session
    with TestClient(app, client=("127.0.0.1", 51000)) as client:
        response = client.get(
            "/api/lead-recovery/overdue?limit=101",
            headers={"host": "127.0.0.1"},
        )

    assert response.status_code == 422


# --- From test_action_routes.py ---

class FakeService:
    def __init__(self):
        self.calls = []

    def decide(self, **kwargs):
        self.calls.append(kwargs)
        return DecisionResult(
            proposal_id=kwargs["proposal_id"],
            proposal_status="approved",
            action_type="create_follow_up_task",
            business_record_type="follow_up_task",
            business_record_id=44,
        )


def test_approve_route_calls_service_and_returns_created_record():
    fake = FakeService()
    previous = action_routes._service
    action_routes._service = fake
    try:
        app = FastAPI()
        app.dependency_overrides[require_local_request] = lambda: None
        app.include_router(action_routes.router)
        response = TestClient(app).post(
            "/api/action-proposals/12/approve",
            json={"decision_note": "Reviewed"},
        )
    finally:
        action_routes._service = previous

    assert response.status_code == 200
    assert response.json()["business_record_id"] == 44
    assert fake.calls[0]["actor_label"] == "local_operator"
    assert fake.calls[0]["decision"] == "approve"


def test_reject_route_does_not_accept_forged_actor_fields():
    fake = FakeService()
    previous = action_routes._service
    action_routes._service = fake
    try:
        app = FastAPI()
        app.dependency_overrides[require_local_request] = lambda: None
        app.include_router(action_routes.router)
        response = TestClient(app).post(
            "/api/action-proposals/12/reject",
            json={"actor_label": "admin"},
        )
    finally:
        action_routes._service = previous

    assert response.status_code == 422
    assert fake.calls == []


class FailingService:
    def decide(self, **kwargs):
        raise DatabaseOperationFailed("database offline")


def test_database_failure_returns_service_unavailable_not_success():
    previous = action_routes._service
    action_routes._service = FailingService()
    try:
        app = FastAPI()
        app.dependency_overrides[require_local_request] = lambda: None
        app.include_router(action_routes.router)
        response = TestClient(app).post("/api/action-proposals/12/approve", json={})
    finally:
        action_routes._service = previous

    assert response.status_code == 503
    assert "no action was confirmed" in response.json()["detail"]


def test_approval_route_rejects_requests_without_local_access_override():
    app = FastAPI()
    app.include_router(action_routes.router)

    response = TestClient(app).post(
        "/api/action-proposals/12/approve",
        json={},
    )

    assert response.status_code == 403


# --- From test_policy_routes.py ---

class FakePolicyRuntime:
    def __init__(self, *, duplicate=False):
        self.duplicate = duplicate
        self.upload_calls = []
        self.reindex_calls = []

    def ingest_policy_source(self, **kwargs):
        self.upload_calls.append(kwargs)
        return SimpleNamespace(
            policy_document_id=41,
            chunk_count=3,
            indexed_count=3,
            content_sha256="a" * 64,
            duplicate=self.duplicate,
        )

    def reindex_policy_document(self, *, policy_document_id):
        self.reindex_calls.append(policy_document_id)
        return SimpleNamespace(
            policy_document_id=policy_document_id,
            indexed_count=3,
            vector_record_ids=("vector-1", "vector-2", "vector-3"),
            content_sha256="b" * 64,
        )


def _client(app):
    return TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        client=("127.0.0.1", 54321),
    )


def test_local_policy_upload_calls_runtime_and_returns_created():
    app = create_app(AppSettings("local", False, False))
    runtime = FakePolicyRuntime()
    app.dependency_overrides[get_policy_knowledge_runtime] = lambda: runtime

    with _client(app) as client:
        response = client.post(
            "/api/policies",
            data={
                "document_code": "TD-POLICY",
                "title": "Test Drive Policy",
                "version_label": "v1",
            },
            files={"file": ("test-drive.md", b"# Policy\n\nCheck the vehicle.", "text/markdown")},
        )

    assert response.status_code == 201
    assert response.json()["policy_document_id"] == 41
    assert runtime.upload_calls[0]["filename"] == "test-drive.md"
    assert runtime.upload_calls[0]["content"] == b"# Policy\n\nCheck the vehicle."


def test_duplicate_policy_upload_returns_ok_not_created():
    app = create_app(AppSettings("local", False, False))
    runtime = FakePolicyRuntime(duplicate=True)
    app.dependency_overrides[get_policy_knowledge_runtime] = lambda: runtime

    with _client(app) as client:
        response = client.post(
            "/api/policies",
            data={"document_code": "TD-POLICY", "title": "Policy", "version_label": "v1"},
            files={"file": ("policy.txt", b"Policy text", "text/plain")},
        )

    assert response.status_code == 200
    assert response.json()["duplicate"] is True


def test_policy_reindex_route_calls_runtime():
    app = create_app(AppSettings("local", False, False))
    runtime = FakePolicyRuntime()
    app.dependency_overrides[get_policy_knowledge_runtime] = lambda: runtime

    with _client(app) as client:
        response = client.post("/api/policies/41/reindex")

    assert response.status_code == 200
    assert response.json()["indexed_count"] == 3
    assert runtime.reindex_calls == [41]


def test_policy_routes_are_not_mounted_in_production():
    from route_helpers import route_paths

    app = create_app(AppSettings("production", False, False))
    paths = route_paths(app)

    assert "/api/policies" not in paths
    assert "/api/policies/{policy_document_id}/reindex" not in paths


def test_policy_upload_rejects_non_loopback_client():
    app = create_app(AppSettings("local", False, False))
    runtime = FakePolicyRuntime()
    app.dependency_overrides[get_policy_knowledge_runtime] = lambda: runtime
    client = TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        client=("192.0.2.20", 54321),
    )

    response = client.post(
        "/api/policies",
        data={"document_code": "TD-POLICY", "title": "Policy", "version_label": "v1"},
        files={"file": ("policy.txt", b"Policy text", "text/plain")},
    )

    assert response.status_code == 403
    assert runtime.upload_calls == []


def test_policy_upload_rejects_path_in_filename():
    app = create_app(AppSettings("local", False, False))
    runtime = FakePolicyRuntime()
    app.dependency_overrides[get_policy_knowledge_runtime] = lambda: runtime

    with _client(app) as client:
        response = client.post(
            "/api/policies",
            data={"document_code": "TD-POLICY", "title": "Policy", "version_label": "v1"},
            files={"file": ("../policy.txt", b"Policy text", "text/plain")},
        )

    assert response.status_code == 415
    assert runtime.upload_calls == []


def test_policy_upload_rejects_non_loopback_browser_origin():
    app = create_app(AppSettings("local", False, False))
    runtime = FakePolicyRuntime()
    app.dependency_overrides[get_policy_knowledge_runtime] = lambda: runtime

    with _client(app) as client:
        response = client.post(
            "/api/policies",
            headers={"Origin": "https://example.com"},
            data={"document_code": "TD-POLICY", "title": "Policy", "version_label": "v1"},
            files={"file": ("policy.txt", b"Policy text", "text/plain")},
        )

    assert response.status_code == 403
    assert runtime.upload_calls == []
