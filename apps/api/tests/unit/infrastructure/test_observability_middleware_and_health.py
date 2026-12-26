"""Unit tests for Part 1 backend foundation modules."""

from __future__ import annotations

import json
import logging
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from idatenops.infrastructure import database
from idatenops.infrastructure.errors import (
    AuthorizationError,
    TenantIsolationError,
)
from idatenops.infrastructure.llm_provider import LLMProviderError, ModelRouter
from idatenops.infrastructure.logging import (
    StructuredJsonFormatter,
    bind_log_context,
    redact_sensitive_text,
    reset_log_context,
    sanitize_log_value,
)
from idatenops.infrastructure.metrics import MetricsRegistry
from idatenops.infrastructure.middleware import SlidingWindowRateLimiter
from idatenops.infrastructure.settings import AppSettings
from idatenops.main import create_app


def test_redact_sensitive_text_masks_secrets_and_pii():
    raw = (
        "Authorization: Bearer abc.def.ghi password=supersecret "
        "contact buyer@example.com or +919876543210"
    )
    cleaned = redact_sensitive_text(raw)
    assert "abc.def.ghi" not in cleaned
    assert "supersecret" not in cleaned
    assert "buyer@example.com" not in cleaned
    assert "9876543210" not in cleaned
    assert "[REDACTED]" in cleaned
    assert "[EMAIL]" in cleaned
    assert "[PHONE]" in cleaned


def test_structured_json_formatter_includes_context_and_redacts_fields():
    formatter = StructuredJsonFormatter()
    tokens = bind_log_context(
        request_id="req-123",
        correlation_id="corr-456",
        tenant_id=7,
        actor_type="ai_agent",
        actor_id="savitar-1",
    )
    try:
        record = logging.LogRecord(
            name="idatenops.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Test password=secret_pw",
            args=(),
            exc_info=None,
        )
        record.structured_fields = {
            "raw_prompt": "hidden instructions",
            "lead_id": 42,
        }
        payload = json.loads(formatter.format(record))
    finally:
        reset_log_context(tokens)

    assert payload["request_id"] == "req-123"
    assert payload["correlation_id"] == "corr-456"
    assert payload["tenant_id"] == 7
    assert payload["actor_type"] == "ai_agent"
    assert payload["actor_id"] == "savitar-1"
    assert "secret_pw" not in payload["message"]
    assert payload["fields"]["raw_prompt"] == "[REDACTED]"
    assert payload["fields"]["lead_id"] == 42


def test_sanitize_log_value_handles_nested_structures():
    data = {"user": {"token": "xyz", "name": "ok"}, "items": [{"email": "a@b.co"}]}
    sanitized = sanitize_log_value("root", data)
    assert sanitized["user"]["token"] == "[REDACTED]"
    assert sanitized["user"]["name"] == "ok"
    assert sanitized["items"][0]["email"] == "[REDACTED]"


def test_metrics_registry_computes_percentiles_and_rates():
    metrics = MetricsRegistry()
    for ms in (10.0, 20.0, 30.0, 40.0, 100.0):
        metrics.record_request(status_code=200, duration_ms=ms)
    metrics.record_request(status_code=503, duration_ms=50.0)
    metrics.record_workflow(
        status="succeeded", duration_ms=200.0, model_calls=2, tool_calls=3, estimated_cost_usd=0.01
    )
    metrics.record_workflow(
        status="failed", duration_ms=400.0, model_calls=1, tool_calls=1, retries=2, estimated_cost_usd=0.02
    )
    snap = metrics.snapshot()
    assert snap["counters"]["http_requests_total"] == 6
    assert snap["counters"]["http_errors_5xx_total"] == 1
    assert snap["counters"]["model_calls_total"] == 3
    assert snap["counters"]["tool_calls_total"] == 4
    assert snap["counters"]["retries_total"] == 2
    assert snap["rates"]["workflow_failure_rate"] == 0.5
    assert snap["estimated_cost_usd"] == 0.03
    assert snap["latencies_ms"]["http"]["p50"] is not None
    assert snap["latencies_ms"]["http"]["p95"] >= snap["latencies_ms"]["http"]["p50"]


def test_rate_limiter_enforces_sliding_window():
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=10.0)
    assert limiter.allow("ip1", now=1.0) == (True, 0)
    assert limiter.allow("ip1", now=2.0) == (True, 0)
    allowed, retry = limiter.allow("ip1", now=3.0)
    assert allowed is False
    assert retry >= 1
    assert limiter.allow("ip1", now=12.0)[0] is True


def test_app_settings_require_strong_jwt_secret_in_production():
    prod = AppSettings(app_env="production", enable_dev_endpoints=False, enable_mcp=False)
    with pytest.raises(ValueError, match="IDATENOPS_JWT_SECRET_KEY"):
        prod.require_jwt_secret()

    weak = AppSettings(
        app_env="production",
        enable_dev_endpoints=False,
        enable_mcp=False,
        jwt_secret_key="too-short",
    )
    with pytest.raises(ValueError, match="32 characters"):
        weak.require_jwt_secret()

    strong = AppSettings(
        app_env="production",
        enable_dev_endpoints=False,
        enable_mcp=False,
        jwt_secret_key="a" * 32,
    )
    assert len(strong.require_jwt_secret()) == 32


def test_database_url_supports_component_env_vars(monkeypatch):
    monkeypatch.delenv("IDATENOPS_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_PORT", "3306")
    monkeypatch.setenv("DB_NAME", "IdatenOps")
    monkeypatch.setenv("DB_USER", "dev_user")
    monkeypatch.setenv("DB_PASSWORD", "test_only_pw")

    url = database._database_url()
    assert url.drivername == "mysql+pymysql"
    assert url.database == "IdatenOps"
    assert url.username == "dev_user"


def test_model_router_selects_task_model_and_falls_back():
    fast = Mock(provider_name="ollama", model="fast-model")
    fast.generate_structured.side_effect = LLMProviderError("down")
    fallback = Mock(provider_name="ollama", model="backup-model")
    fallback.generate_structured.return_value = '{"ok": true}'

    router = ModelRouter(
        default_provider=fallback,
        task_providers={"classification": fast},
        fallback_provider=fallback,
    )
    content, prov, model = router.generate_structured(
        task="classification",
        messages=[{"role": "user", "content": "hi"}],
        response_schema={"type": "object"},
    )
    assert content == '{"ok": true}'
    assert prov == "ollama"
    assert model == "backup-model"


def test_middleware_headers_error_envelope_and_health_routes(monkeypatch):
    import idatenops.api.health_routes as health_module

    monkeypatch.setattr(health_module, "check_mysql_health", lambda: {"status": "ok"})
    monkeypatch.setattr(
        health_module,
        "check_llm_health",
        lambda _req: {"status": "unavailable", "reason": "ConnectError"},
    )

    app = create_app(
        AppSettings(
            app_env="local",
            enable_dev_endpoints=False,
            enable_mcp=False,
            rate_limit_enabled=True,
            rate_limit_requests_per_minute=20,
        )
    )

    @app.get("/api/test-auth-err")
    def _raise_tenant():
        raise TenantIsolationError("Cross-tenant access denied.")

    @app.get("/api/test-boom")
    def _raise_boom():
        raise RuntimeError("secret internal sql detail")

    with TestClient(app, raise_server_exceptions=False) as client:
        ready = client.get("/health/ready", headers={"X-Request-ID": "req-abc-1"})
        assert ready.status_code == 200
        assert ready.headers["X-Request-ID"] == "req-abc-1"
        assert ready.headers["X-Content-Type-Options"] == "nosniff"
        assert ready.headers["X-Frame-Options"] == "DENY"

        deps = client.get("/health/dependencies")
        assert deps.status_code == 200
        assert deps.json()["dependencies"]["mysql"]["status"] == "ok"
        assert deps.json()["dependencies"]["llm"]["status"] == "unavailable"

        err = client.get("/api/test-auth-err")
        assert err.status_code == 403
        assert err.json()["error"]["code"] == "tenant_access_denied"
        assert err.headers["Cache-Control"] == "no-store"

        boom = client.get("/api/test-boom")
        assert boom.status_code == 500
        assert boom.json()["error"]["code"] == "internal_error"
        assert "secret internal sql detail" not in boom.text
