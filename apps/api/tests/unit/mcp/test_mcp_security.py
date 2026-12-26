"""Tests for MCP URL and local endpoint security boundaries."""

import asyncio

from idatenops.mcp.security import (
    LocalOnlyMCPMiddleware,
    MCPServerURLValidationError,
    is_mcp_enabled_for_environment,
    validate_mcp_server_url,
)


def test_http_loopback_url_is_allowed_for_local_development():
    assert (
        validate_mcp_server_url("http://localhost:8000/mcp")
        == "http://localhost:8000/mcp"
    )
    assert validate_mcp_server_url("http://127.0.0.1:8000/mcp")
    assert validate_mcp_server_url("http://[::1]:8000/mcp")


def test_remote_http_url_is_rejected():
    try:
        validate_mcp_server_url("http://mcp.internal:8000/mcp")
    except MCPServerURLValidationError:
        pass
    else:
        raise AssertionError("Remote HTTP URLs must be rejected")


def test_remote_https_requires_exact_trusted_host():
    try:
        validate_mcp_server_url("https://mcp.example.com/mcp")
    except MCPServerURLValidationError:
        pass
    else:
        raise AssertionError("Unlisted HTTPS host must be rejected")

    assert validate_mcp_server_url(
        "https://mcp.example.com/mcp",
        allowed_https_hosts={"mcp.example.com"},
    ) == "https://mcp.example.com/mcp"


def test_url_with_credentials_query_or_fragment_is_rejected():
    unsafe_urls = [
        "http://user:password@localhost:8000/mcp",
        "http://localhost:8000/mcp?token=secret",
        "http://localhost:8000/mcp#fragment",
    ]
    for url in unsafe_urls:
        try:
            validate_mcp_server_url(url)
        except MCPServerURLValidationError:
            continue
        raise AssertionError(f"Unsafe URL was accepted: {url}")


def test_local_only_middleware_allows_loopback_and_rejects_remote_client():
    calls = []

    async def app(scope, receive, send):
        calls.append("inner")
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    middleware = LocalOnlyMCPMiddleware(app)

    async def exercise(client_host):
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)

        await middleware(
            {
                "type": "http",
                "method": "POST",
                "path": "/mcp",
                "client": (client_host, 12345),
                "headers": [(b"host", b"localhost:8000")],
            },
            receive,
            send,
        )
        return sent

    local_response = asyncio.run(exercise("127.0.0.1"))
    remote_response = asyncio.run(exercise("203.0.113.10"))

    assert local_response[0]["status"] == 200
    assert remote_response[0]["status"] == 403
    assert calls == ["inner"]


def test_local_only_middleware_rejects_missing_client_address():
    async def app(scope, receive, send):
        raise AssertionError("Inner app must not run without a client address")

    middleware = LocalOnlyMCPMiddleware(app)
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(
        middleware(
            {"type": "http", "method": "POST", "path": "/mcp", "headers": [(b"host", b"localhost:8000")]},
            receive,
            send,
        )
    )

    assert sent[0]["status"] == 403


def test_local_only_middleware_rejects_non_loopback_host_header():
    async def app(scope, receive, send):
        raise AssertionError("Inner app must not run for an untrusted Host header")

    middleware = LocalOnlyMCPMiddleware(app)
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(
        middleware(
            {
                "type": "http",
                "method": "POST",
                "path": "/mcp",
                "client": ("127.0.0.1", 12345),
                "headers": [(b"host", b"attacker.example")],
            },
            receive,
            send,
        )
    )

    assert sent[0]["status"] == 403


def test_local_only_middleware_rejects_remote_browser_origin():
    async def app(scope, receive, send):
        raise AssertionError("Inner app must not run for a remote Origin")

    middleware = LocalOnlyMCPMiddleware(app)
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(
        middleware(
            {
                "type": "http",
                "method": "POST",
                "path": "/mcp",
                "client": ("127.0.0.1", 12345),
                "headers": [
                    (b"host", b"localhost:8000"),
                    (b"origin", b"https://attacker.example"),
                ],
            },
            receive,
            send,
        )
    )

    assert sent[0]["status"] == 403


def test_mcp_is_enabled_only_in_explicit_local_development_modes():
    assert is_mcp_enabled_for_environment("local", "true") is True
    assert is_mcp_enabled_for_environment("DEVELOPMENT", " TRUE ") is True
    assert is_mcp_enabled_for_environment("production", "true") is False
    assert is_mcp_enabled_for_environment("staging", "true") is False
    assert is_mcp_enabled_for_environment("unknown", "true") is False
    assert is_mcp_enabled_for_environment("local", "false") is False


def test_mcp_url_must_use_the_project_mcp_endpoint_path():
    for url in (
        "http://localhost:8000/",
        "http://localhost:8000/admin",
        "http://localhost:8000/mcp/extra",
    ):
        try:
            validate_mcp_server_url(url)
        except MCPServerURLValidationError:
            continue
        raise AssertionError(f"Unexpected MCP endpoint path was accepted: {url}")


def test_mcp_url_rejects_invalid_ports():
    for url in (
        "http://localhost:0/mcp",
        "http://localhost:70000/mcp",
        "http://localhost:not-a-port/mcp",
    ):
        try:
            validate_mcp_server_url(url)
        except MCPServerURLValidationError:
            continue
        raise AssertionError(f"Invalid port was accepted: {url}")


def test_local_only_middleware_accepts_same_origin_browser_request():
    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    middleware = LocalOnlyMCPMiddleware(app)
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(
        middleware(
            {
                "type": "http",
                "scheme": "http",
                "method": "POST",
                "path": "/mcp",
                "client": ("127.0.0.1", 12345),
                "headers": [
                    (b"host", b"localhost:8000"),
                    (b"origin", b"http://localhost:8000"),
                ],
            },
            receive,
            send,
        )
    )

    assert sent[0]["status"] == 200


def test_local_only_middleware_rejects_cross_origin_local_port():
    async def app(scope, receive, send):
        raise AssertionError("Cross-origin request must not reach the MCP app")

    middleware = LocalOnlyMCPMiddleware(app)
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(
        middleware(
            {
                "type": "http",
                "scheme": "http",
                "method": "POST",
                "path": "/mcp",
                "client": ("127.0.0.1", 12345),
                "headers": [
                    (b"host", b"localhost:8000"),
                    (b"origin", b"http://localhost:5173"),
                ],
            },
            receive,
            send,
        )
    )

    assert sent[0]["status"] == 403


def test_mcp_requires_explicit_enable_flag_even_in_local_mode():
    assert is_mcp_enabled_for_environment("local", "") is False
    assert is_mcp_enabled_for_environment("local", "false") is False
