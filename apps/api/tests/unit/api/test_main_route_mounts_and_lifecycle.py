from idatenops.infrastructure.settings import AppSettings
from idatenops.main import create_app
from fastapi.testclient import TestClient
from idatenops.main import app
import pytest
from fastapi import HTTPException
from starlette.requests import Request
from idatenops.api.local_access import require_local_request

# --- From test_main_action_route_mount.py ---

def test_local_application_mounts_human_decision_routes(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("IDATENOPS_ENABLE_MCP", "false")
    monkeypatch.setenv("IDATENOPS_ENABLE_DEV_ENDPOINTS", "false")

    from idatenops.main import app
    from route_helpers import route_paths

    paths = route_paths(app)
    assert "/api/action-proposals/{proposal_id}/approve" in paths
    assert "/api/action-proposals/{proposal_id}/reject" in paths


def test_production_application_does_not_mount_local_approval_routes(monkeypatch):
    import importlib
    import idatenops.main as main_module

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("IDATENOPS_ENABLE_MCP", "false")
    monkeypatch.setenv("IDATENOPS_ENABLE_DEV_ENDPOINTS", "false")
    from route_helpers import route_paths

    app = importlib.reload(main_module).app
    paths = route_paths(app)
    assert "/api/action-proposals/{proposal_id}/approve" not in paths
    assert "/api/action-proposals/{proposal_id}/reject" not in paths


# --- From test_main_manual_booking_route_mount.py ---

def test_manual_booking_route_is_mounted_only_outside_production():
    local_app = create_app(AppSettings(
        app_env="local",
        enable_dev_endpoints=False,
        enable_mcp=False,
    ))
    from route_helpers import has_route

    assert has_route(local_app, "/api/test-drive-bookings", "POST")

    production_app = create_app(AppSettings(
        app_env="production",
        enable_dev_endpoints=False,
        enable_mcp=False,
    ))
    assert not has_route(production_app, "/api/test-drive-bookings")


# --- From test_main_lifecycle.py ---

def test_app_factory_mounts_local_decision_routes():
    app = create_app(
        AppSettings(
            app_env="local",
            enable_dev_endpoints=False,
            enable_mcp=False,
        )
    )

    from route_helpers import route_paths

    paths = route_paths(app)

    assert "/api/action-proposals/{proposal_id}/approve" in paths
    assert "/api/action-proposals/{proposal_id}/reject" in paths


def test_app_factory_hides_local_decision_routes_in_production():
    app = create_app(
        AppSettings(
            app_env="production",
            enable_dev_endpoints=False,
            enable_mcp=False,
        )
    )

    from route_helpers import route_paths

    paths = route_paths(app)

    assert "/api/action-proposals/{proposal_id}/approve" not in paths
    assert "/api/action-proposals/{proposal_id}/reject" not in paths


def test_app_lifespan_disposes_database_resources(monkeypatch):
    import idatenops.main as main_module

    calls = []
    monkeypatch.setattr(
        main_module,
        "dispose_database",
        lambda: calls.append("disposed"),
    )
    app = create_app(
        AppSettings(
            app_env="local",
            enable_dev_endpoints=False,
            enable_mcp=False,
        )
    )

    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200

    assert calls == ["disposed"]


def test_mcp_session_manager_starts_and_stops_with_app_lifespan(monkeypatch):
    from contextlib import asynccontextmanager

    import idatenops.main as main_module
    from fastapi import FastAPI

    events = []

    class FakeSessionManager:
        @asynccontextmanager
        async def run(self):
            events.append("started")
            try:
                yield
            finally:
                events.append("stopped")

    class FakeMCPServer:
        session_manager = FakeSessionManager()

        def streamable_http_app(self, *, streamable_http_path):
            assert streamable_http_path == "/"
            return FastAPI()

    monkeypatch.setattr(
        main_module,
        "build_mcp_server",
        lambda: FakeMCPServer(),
    )
    monkeypatch.setattr(main_module, "dispose_database", lambda: None)

    app = create_app(
        AppSettings(
            app_env="local",
            enable_dev_endpoints=False,
            enable_mcp=True,
        )
    )

    from route_helpers import route_paths

    assert "/mcp" in route_paths(app)

    with TestClient(app):
        assert events == ["started"]

    assert events == ["started", "stopped"]


def test_mcp_setup_failure_does_not_stop_core_api(monkeypatch):
    import idatenops.main as main_module

    def fail_to_build_mcp_server():
        raise RuntimeError("optional SDK is unavailable")

    monkeypatch.setattr(
        main_module,
        "build_mcp_server",
        fail_to_build_mcp_server,
    )
    monkeypatch.setattr(main_module, "dispose_database", lambda: None)

    app = create_app(
        AppSettings(
            app_env="local",
            enable_dev_endpoints=False,
            enable_mcp=True,
        )
    )

    from route_helpers import route_paths

    paths = route_paths(app)
    assert "/mcp" not in paths

    with TestClient(app) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200


# --- From test_api.py ---

client = TestClient(app)


def test_health_endpoint() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "idatenops-api"}


def test_dev_policy_endpoint_evaluates_snapshot_without_booking() -> None:
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    payload = {
        "lead_id": 1,
        "lead_location_id": 10,
        "contact_permission": "permitted",
        "activities": [
            {
                "activity_id": 101,
                "lead_id": 1,
                "activity_type": "test_drive_requested",
                "direction": "inbound",
                "occurred_at_utc": (now - timedelta(minutes=5)).isoformat(),
            }
        ],
        "listing": {
            "listing_id": 50,
            "location_id": 10,
            "listing_status": "available",
            "inspection_status": "passed",
        },
        "salesperson": {
            "team_member_id": 7,
            "location_id": 10,
            "is_active": True,
            "is_test_drive_eligible": True,
        },
        "slot": {
            "test_drive_slot_id": 90,
            "location_id": 10,
            "starts_at_utc": (now + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0).isoformat(),
            "ends_at_utc": (now + timedelta(days=1)).replace(hour=10, minute=30, second=0, microsecond=0).isoformat(),
            "status": "open",
            "turnaround_buffer_minutes": 15,
        },
        "vehicle_has_unresolved_checkout": False,
        "vehicle_has_active_conflict": False,
        "salesperson_has_active_conflict": False,
    }
    response = client.post("/api/v1/dev/test-drive-eligibility", json=payload)

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["eligible"] is True
    assert result["matched_request_activity_id"] == 101
    assert result["reservation_created"] is False


# --- From test_local_access.py ---

def make_request(
    *,
    client_host: str | None = "127.0.0.1",
    host: str = "localhost:8000",
    origin: str | None = None,
    forwarded_for: str | None = None,
) -> Request:
    headers = [(b"host", host.encode("latin-1"))]
    if origin is not None:
        headers.append((b"origin", origin.encode("latin-1")))
    if forwarded_for is not None:
        headers.append((b"x-forwarded-for", forwarded_for.encode("latin-1")))
    client = (client_host, 12345) if client_host is not None else None
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/action-proposals/1/approve",
            "raw_path": b"/api/action-proposals/1/approve",
            "query_string": b"",
            "headers": headers,
            "client": client,
            "server": ("127.0.0.1", 8000),
        }
    )


def test_local_access_accepts_loopback_client_and_host():
    require_local_request(make_request())


def test_local_access_accepts_ipv6_loopback():
    require_local_request(
        make_request(client_host="::1", host="[::1]:8000")
    )


@pytest.mark.parametrize(
    "candidate",
    [
        make_request(client_host="203.0.113.10"),
        make_request(client_host=None),
        make_request(host="attacker.example"),
        make_request(host="localhost.evil.example"),
        make_request(host="localhost:70000"),
        make_request(origin="https://attacker.example"),
        make_request(origin="https://localhost:8000"),
        make_request(origin="http://user@localhost:8000"),
    ],
)
def test_local_access_rejects_non_local_or_malformed_request(candidate):
    with pytest.raises(HTTPException) as error:
        require_local_request(candidate)
    assert error.value.status_code == 403


def test_forwarded_for_header_cannot_turn_remote_client_into_local_client():
    request = make_request(
        client_host="203.0.113.10",
        forwarded_for="127.0.0.1",
    )
    with pytest.raises(HTTPException) as error:
        require_local_request(request)
    assert error.value.status_code == 403
