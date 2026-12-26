"""Liveness, readiness, and dependency health endpoints.

Never exposes credentials, database URLs, internal hosts, or stack traces.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

from idatenops.infrastructure.database import get_engine
from idatenops.infrastructure.llm_provider import OllamaProvider

logger = logging.getLogger(__name__)
router = APIRouter(tags=["System"])


def check_mysql_health() -> dict[str, Any]:
    """Probe MySQL connectivity without exposing connection details."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1")).scalar_one()
        return {"status": "ok"}
    except Exception as exc:
        logger.warning("MySQL health check failed (%s)", type(exc).__name__)
        return {"status": "unavailable", "reason": type(exc).__name__}


def check_chroma_health(request: Request) -> dict[str, Any]:
    """Report whether the policy knowledge runtime / Chroma store is loaded."""
    runtime = getattr(request.app.state, "policy_knowledge_runtime", None)
    if runtime is None:
        return {"status": "not_initialized"}
    return {"status": "ok"}


def check_llm_health(request: Request) -> dict[str, Any]:
    """Report configured LLM provider availability without leaking URLs."""
    settings = getattr(request.app.state, "settings", None)
    model_name = getattr(settings, "ollama_model", "qwen3.5:4b")
    try:
        provider = OllamaProvider(model=model_name, timeout_seconds=2.0)
        return provider.health_check()
    except Exception as exc:
        return {"status": "unavailable", "reason": type(exc).__name__}


def check_mcp_health(request: Request) -> dict[str, Any]:
    """Report whether the optional read-only MCP server is mounted."""
    mcp_server = getattr(request.app.state, "mcp_server", None)
    return {"status": "ok" if mcp_server is not None else "disabled"}


@router.get("/health/ready", summary="Database readiness probe")
def readiness_check() -> JSONResponse:
    db = check_mysql_health()
    if db["status"] == "ok":
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "ready", "database": db["status"]},
        )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "not_ready", "database": db["status"]},
    )


@router.get("/health/dependencies", summary="Safe summary of backend dependencies")
def dependencies_health(request: Request) -> dict[str, Any]:
    db = check_mysql_health()
    chroma = check_chroma_health(request)
    llm = check_llm_health(request)
    mcp = check_mcp_health(request)
    core_ok = db["status"] == "ok"
    return {
        "status": "ok" if core_ok else "degraded",
        "dependencies": {
            "mysql": db,
            "chroma": chroma,
            "llm": llm,
            "mcp": mcp,
        },
    }
