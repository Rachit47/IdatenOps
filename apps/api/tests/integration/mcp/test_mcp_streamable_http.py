"""Real loopback HTTP protocol test for the IdatenOps MCP server.

This test uses the official MCP SDK and Uvicorn. It does not need MySQL,
Ollama, Chroma, or a real dealership record. The registry is a safe fake.
"""

from __future__ import annotations

import asyncio
import socket
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from starlette.applications import Starlette
from starlette.routing import Mount

mcp = pytest.importorskip("mcp", reason="Install the optional agent extra")
uvicorn = pytest.importorskip("uvicorn", reason="Install the API runtime dependencies")

from idatenops.mcp.client import get_lead_activity_history_via_mcp
from idatenops.mcp.security import LocalOnlyMCPMiddleware
from idatenops.mcp.server import build_mcp_server


@contextmanager
def fake_session_scope():
    """Provide a placeholder session for the fake registry handler."""
    yield object()


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def test_mcp_client_and_server_exchange_real_streamable_http_messages():
    registry = Mock()
    registry.execute.return_value = SimpleNamespace(
        success=True,
        result=[
            {
                "activity_id": 7,
                "lead_id": 25,
                "activity_type": "message_received",
                "direction": "inbound",
                "occurred_at_utc": "2026-10-25T10:30:00Z",
                "summary_text": "Please call me about the vehicle.",
                "unstructured_note": None,
            }
        ],
        error_code=None,
    )

    mcp_server = build_mcp_server(
        registry=registry,
        session_scope_factory=fake_session_scope,
    )
    asgi_app = Starlette(
        routes=[
            Mount(
                "/mcp",
                app=LocalOnlyMCPMiddleware(
                    mcp_server.streamable_http_app(streamable_http_path="/")
                ),
            )
        ]
    )
    port = _free_loopback_port()
    server = uvicorn.Server(
        uvicorn.Config(
            asgi_app,
            host="127.0.0.1",
            port=port,
            log_level="error",
            lifespan="off",
        )
    )

    async def exercise() -> None:
        async with mcp_server.session_manager.run():
            server_task = asyncio.create_task(server.serve())
            try:
                for _ in range(100):
                    if server.started:
                        break
                    if server_task.done():
                        await server_task
                    await asyncio.sleep(0.05)
                else:
                    raise AssertionError("MCP HTTP server did not start")

                result = await get_lead_activity_history_via_mcp(
                    server_url=f"http://127.0.0.1:{port}/mcp",
                    lead_id=25,
                    limit=10,
                )

                assert result["success"] is True
                assert result["lead_id"] == 25
                assert result["activities"][0]["activity_id"] == 7
                registry.execute.assert_called_once()
            finally:
                server.should_exit = True
                await server_task

    asyncio.run(exercise())
