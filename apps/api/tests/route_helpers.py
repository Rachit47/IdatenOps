"""Helpers for introspecting FastAPI routes across FastAPI/Starlette versions."""

from __future__ import annotations

from fastapi import FastAPI


class _PrefixedRoute:
    def __init__(self, *, path: str, methods: set[str]) -> None:
        self.path = path
        self.methods = methods


def _walk_routes(entries, prefix: str = ""):
    for entry in entries:
        if hasattr(entry, "path"):
            full_path = f"{prefix}{entry.path}" if prefix and not entry.path.startswith(prefix) else entry.path
            yield _PrefixedRoute(
                path=full_path,
                methods=set(getattr(entry, "methods", None) or ()),
            )
        elif hasattr(entry, "original_router"):
            ctx = getattr(entry, "include_context", None)
            extra = getattr(ctx, "prefix", "") or ""
            yield from _walk_routes(entry.original_router.routes, f"{prefix}{extra}")
        elif hasattr(entry, "routes"):
            yield from _walk_routes(entry.routes, prefix)


def iter_app_routes(app: FastAPI):
    """Yield concrete route/mount objects, unwrapping FastAPI _IncludedRouter."""
    yield from _walk_routes(app.routes)


def route_paths(app: FastAPI) -> set[str]:
    """Return all concrete paths and mounts registered on a FastAPI app."""
    return {entry.path for entry in iter_app_routes(app)}


def has_route(app: FastAPI, path: str, method: str | None = None) -> bool:
    """Return whether a route (and optional HTTP method) is registered."""
    for entry in iter_app_routes(app):
        if entry.path != path:
            continue
        if method is None:
            return True
        if method.upper() in entry.methods:
            return True
    return False
