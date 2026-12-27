"""FastAPI application factory and runtime lifecycle for IdatenOps."""

from __future__ import annotations

import logging
from threading import Lock
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from idatenops import __version__
from idatenops.api.action_routes import router as action_router
from idatenops.api.health_routes import router as health_router
from idatenops.api.policy_routes import router as policy_router
from idatenops.api.test_drive_routes import router as test_drive_router
from idatenops.api.v1.assistant_v1_routes import router as assistant_v1_router
from idatenops.api.v1.auth_v1_routes import router as auth_v1_router
from idatenops.api.v1.dealerships_and_crm_v1_routes import (
    router as dealerships_crm_v1_router,
)
from idatenops.api.v1.inventory_tasks_and_drives_v1_routes import (
    router as inventory_tasks_drives_v1_router,
)
from idatenops.api.v1.owner_and_reports_v1_routes import (
    router as owner_reports_v1_router,
)
from idatenops.api.v1.portal_comms_policies_audit_v1_routes import (
    router as portal_comms_policies_audit_v1_router,
)
from idatenops.infrastructure.database import dispose_database
from idatenops.infrastructure.errors import register_exception_handlers
from idatenops.infrastructure.logging import configure_logging
from idatenops.infrastructure.middleware import (
    RateLimitMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
    SlidingWindowRateLimiter,
    configure_cors,
)
from idatenops.infrastructure.settings import AppSettings, get_settings
from idatenops.mcp.security import (
    LocalOnlyMCPMiddleware,
    is_mcp_enabled_for_environment,
)
from idatenops.mcp.server import build_mcp_server

logger = logging.getLogger(__name__)


def _load_workspace_routers():
    """Load routers that are part of the full repository but may be absent
    from the focused backend snapshot used for preparation and testing.

    Only a missing target module is treated as optional. Import errors inside
    an existing route module are allowed to surface instead of being hidden.
    """

    try:
        from idatenops.api.routes import dev_router, router as workspace_router
    except ModuleNotFoundError as exc:
        if exc.name != "idatenops.api.routes":
            raise
        dev_router = None
        workspace_router = None

    try:
        from idatenops.api.lead_recovery_routes import (
            router as lead_recovery_router,
        )
    except ModuleNotFoundError as exc:
        if exc.name != "idatenops.api.lead_recovery_routes":
            raise
        lead_recovery_router = None

    return workspace_router, lead_recovery_router, dev_router


def create_app(settings: AppSettings | None = None) -> FastAPI:
    """Build the FastAPI app with settings and optional local MCP support.

    The factory makes app creation testable. It also keeps environment
    decisions in one place rather than scattering them across route modules.
    """

    app_settings = settings or get_settings()
    configure_logging(
        level=app_settings.log_level,
        json_format=app_settings.log_json,
    )
    workspace_router, lead_recovery_router, dev_router = (
        _load_workspace_routers()
    )

    mcp_server = None
    mcp_asgi_app = None
    if is_mcp_enabled_for_environment(
        app_settings.app_env,
        str(app_settings.enable_mcp).lower(),
    ):
        try:
            mcp_server = build_mcp_server()
            # The mounted public path is /mcp, not /mcp/mcp.
            mcp_asgi_app = mcp_server.streamable_http_app(
                streamable_http_path="/",
            )
        except Exception as exc:
            # Optional AI tooling must not stop the core workspace API.
            logger.warning(
                "MCP endpoint disabled because optional setup failed (%s).",
                type(exc).__name__,
            )
            mcp_server = None
            mcp_asgi_app = None

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        """Own long-lived runtime resources for this FastAPI application."""

        try:
            if mcp_server is None:
                yield
            else:
                async with mcp_server.session_manager.run():
                    yield
        finally:
            # Drop the lazy model/vector runtime before releasing DB resources.
            application.state.policy_knowledge_runtime = None
            # Engine creation is lazy. This is safe even if no DB route ran.
            dispose_database()

    application = FastAPI(
        title="IdatenOps API",
        summary="AI-assisted workspace for pre-owned automotive retail",
        version=__version__,
        description=(
            "IdatenOps local MVP API. Human approval routes revalidate "
            "pending proposals before creating internal tasks or test-drive "
            "bookings."
        ),
        lifespan=lifespan,
    )
    application.state.settings = app_settings
    application.state.mcp_server = mcp_server
    application.state.policy_knowledge_runtime = None
    application.state.policy_runtime_lock = Lock()

    register_exception_handlers(application)
    application.add_middleware(
        RateLimitMiddleware,
        limiter=SlidingWindowRateLimiter(
            max_requests=app_settings.rate_limit_requests_per_minute,
            window_seconds=60.0,
        ),
        enabled=app_settings.rate_limit_enabled,
    )
    # Register CORS outside RateLimitMiddleware (Starlette executes LIFO) so
    # 429 responses include CORS headers and browsers can read Retry-After.
    configure_cors(application, allowed_origins=app_settings.cors_allowed_origins)
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(RequestContextMiddleware)

    application.include_router(health_router)
    # Authenticated, tenant-scoped /api/v1 routers are enabled in ALL environments.
    application.include_router(auth_v1_router)
    application.include_router(dealerships_crm_v1_router)
    application.include_router(inventory_tasks_drives_v1_router)
    application.include_router(portal_comms_policies_audit_v1_router)
    application.include_router(assistant_v1_router)
    application.include_router(owner_reports_v1_router)
    if workspace_router is not None:
        application.include_router(workspace_router)
    # Lead recovery run controls have no production authentication yet.
    if not app_settings.is_production and lead_recovery_router is not None:
        application.include_router(lead_recovery_router)
        # Preserve /api/v1/lead-recovery/overdue alias used by early workspace tests.
        from idatenops.api.lead_recovery_routes import get_overdue_leads

        application.add_api_route(
            "/api/v1/lead-recovery/overdue",
            get_overdue_leads,
            methods=["GET"],
            tags=["Lead recovery"],
        )

    # These local-MVP routes have no production authentication yet.
    if not app_settings.is_production:
        application.include_router(action_router)
        application.include_router(policy_router)
        application.include_router(test_drive_router)

    if (
        not app_settings.is_production
        and app_settings.enable_dev_endpoints
        and dev_router is not None
    ):
        application.include_router(dev_router)

    # MCP stays local-only until authentication and per-tool authorization
    # exist. The server itself exposes read-only tools only.
    if mcp_asgi_app is not None:
        application.mount(
            "/mcp",
            LocalOnlyMCPMiddleware(mcp_asgi_app),
        )

    return application


app = create_app()
