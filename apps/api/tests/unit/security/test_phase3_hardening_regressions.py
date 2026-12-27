"""Targeted regression tests for Phase 3 hardening, resilience, and observability."""

from __future__ import annotations

import logging
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from idatenops.agent.savitar_memory_store import validate_safe_memory_payload
from idatenops.audit.audit_service import AuditEntryCreate, MySQLAuditRepository
from idatenops.audit.trace_recorder import (
    SQLAlchemyTraceRecorder,
    TraceEventStatus,
    TraceEventType,
    TracePersistenceError,
    TraceRunStatus,
)
from idatenops.communications.communication_providers import (
    SmtpEmailProvider,
    WhatsAppBusinessCloudProvider,
)
from idatenops.customer_portal.customer_portal_service import validate_customer_upload
from idatenops.infrastructure.errors import ValidationAppError
from idatenops.infrastructure.logging import sanitize_log_value
from idatenops.infrastructure.settings import AppSettings
from idatenops.main import create_app
from idatenops.reports.business_reports_repository import STAFF_PERFORMANCE_SQL

TEST_SECRET = "test-jwt-secret-key-at-least-32-chars-long!!"


def test_cors_headers_present_on_429_and_options_not_rate_limited():
    app = create_app(
        AppSettings(
            app_env="production",
            enable_dev_endpoints=False,
            enable_mcp=False,
            jwt_secret_key=TEST_SECRET,
            rate_limit_enabled=True,
            rate_limit_requests_per_minute=10,
            cors_allowed_origins=("https://app.dealer.test",),
        )
    )
    origin = {"Origin": "https://app.dealer.test"}
    with TestClient(app) as client:
        # Preflight OPTIONS succeeds without hitting rate limit.
        pre = client.options(
            "/api/v1/auth/login",
            headers={
                **origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization,X-Tenant-ID",
            },
        )
        assert pre.status_code == 200
        assert "x-tenant-id" in pre.headers.get("access-control-allow-headers", "").lower()

        # Exhaust sensitive limiter (10 rpm on /api/v1/auth/*)
        got_429 = None
        for _ in range(12):
            r = client.post("/api/v1/auth/login", headers=origin, json={})
            if r.status_code == 429:
                got_429 = r
                break
        assert got_429 is not None
        assert got_429.headers.get("access-control-allow-origin") == "https://app.dealer.test"
        assert "retry-after" in {k.lower() for k in got_429.headers}


def test_logging_redacts_new_sensitive_keys_and_audit_rejects_nan():
    cleaned = sanitize_log_value(
        "payload",
        {"pan": "ABCDE1234F", "aadhaar": "123412341234", "recipient_handle": "x@y.com", "ok": 1},
    )
    assert cleaned["pan"] == "[REDACTED]"
    assert cleaned["aadhaar"] == "[REDACTED]"
    assert cleaned["recipient_handle"] == "[REDACTED]"
    assert cleaned["ok"] == 1

    class FakeSession:
        def execute(self, *_a, **_kw):
            return SimpleNamespace(lastrowid=1)

    with pytest.raises(ValueError):
        MySQLAuditRepository(FakeSession()).insert(
            AuditEntryCreate(
                tenant_id=1,
                actor_type="human",
                actor_label="owner:1",
                action_name="bad_float",
                target_type="test",
                after_state={"ratio": float("nan")},
            )
        )


def test_comms_providers_block_multi_recipient_crlf_and_bad_config():
    res = SmtpEmailProvider(
        host="smtp.example.com", port=587, sender="noreply@dealer.test"
    ).send(
        recipient="a@example.com, b@example.com",
        subject="Hi\r\nBcc: evil@example.com",
        body="Hello",
        idempotency_key="k1",
    )
    assert res.success is False
    assert res.error_code == "smtp_invalid_address"

    wa_bad = WhatsAppBusinessCloudProvider(
        access_token="tok", phone_number_id="12345/../../evil", api_version="v21.0"
    ).send(recipient="+919876543210", subject=None, body="Hi", idempotency_key="k2")
    assert wa_bad.success is False
    assert wa_bad.error_code == "whatsapp_invalid_config"

    class BadJsonResp:
        status_code = 200
        content = b"<html>proxy error</html>"

        def json(self):
            raise ValueError("not json")

    wa_json = WhatsAppBusinessCloudProvider(
        access_token="tok",
        phone_number_id="1234567890",
        http_post=lambda *_a, **_kw: BadJsonResp(),
    ).send(recipient="+919876543210", subject=None, body="Hi", idempotency_key="k3")
    assert wa_json.success is False
    assert wa_json.error_code == "whatsapp_invalid_response"


def test_trace_recorder_blocks_cross_tenant_uuid_and_terminal_mutations():
    class FakeResult:
        def __init__(self, row=None, rowcount=1):
            self.row = row
            self.rowcount = rowcount

        def mappings(self):
            return self

        def first(self):
            return self.row

    class FakeSession:
        def __init__(self, result):
            self.result = result

        def begin(self):
            return nullcontext()

        def execute(self, _stmt, _params):
            return self.result

    # Cross-tenant start_run reuse blocked
    rec1 = SQLAlchemyTraceRecorder(
        session_scope_factory=lambda: nullcontext(
            FakeSession(FakeResult({"agent_run_id": 5, "run_type": "single_lead_investigation", "tenant_id": 2}))
        )
    )
    with pytest.raises(TracePersistenceError, match="another tenant"):
        rec1.start_run(
            run_uuid="12345678-1234-5678-1234-567812345678",
            run_type="single_lead_investigation",
            tenant_id=1,
        )

    # Appending event to completed run blocked
    rec2 = SQLAlchemyTraceRecorder(
        session_scope_factory=lambda: nullcontext(
            FakeSession(FakeResult({"agent_run_id": 5, "run_status": "succeeded"}))
        )
    )
    with pytest.raises(TracePersistenceError, match="completed"):
        rec2.record_event(
            run_id=5,
            event_type=TraceEventType.TOOL_CALL,
            component_name="tool",
            event_status=TraceEventStatus.SUCCEEDED,
        )

    # finish_run refuses overwriting terminal run (rowcount == 0)
    rec3 = SQLAlchemyTraceRecorder(
        session_scope_factory=lambda: nullcontext(FakeSession(FakeResult(rowcount=0)))
    )
    with pytest.raises(TracePersistenceError):
        rec3.finish_run(run_id=5, run_status=TraceRunStatus.FAILED, duration_ms=10)


def test_memory_scan_bounds_nesting_depth():
    nested: dict = {"leaf": "ok"}
    for _ in range(10):
        nested = {"child": nested}
    with pytest.raises(ValidationAppError, match="depth"):
        validate_safe_memory_payload("deep_pref", nested)


def test_upload_magic_bytes_block_polyglots_and_mismatches():
    with pytest.raises(ValidationAppError, match="PDF"):
        validate_customer_upload(
            filename="evil.pdf",
            mime_type="application/pdf",
            content=b"<html><script>alert(1)</script></html>",
        )
    with pytest.raises(ValidationAppError, match="PNG"):
        validate_customer_upload(
            filename="fake.png",
            mime_type="image/png",
            content=b"%PDF-1.4",
        )
    with pytest.raises(ValidationAppError, match="JPEG"):
        validate_customer_upload(
            filename="fake.jpg",
            mime_type="image/png",
            content=b"\xff\xd8\xff\xe0",
        )


def test_staff_performance_sql_avoids_three_way_cartesian_join():
    sql = str(STAFF_PERFORMANCE_SQL).lower()
    assert sql.count("group by assigned_team_member_id") == 3
    assert "count(distinct" not in sql
