"""Loopback-only access checks for local administration endpoints.

This is a development safety boundary, not user authentication. These routes
must remain disabled in production until authentication and operator roles exist.
"""
from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, status


def _is_loopback(value: str | None) -> bool:
    if not value:
        return False
    normalized = value.rstrip(".").lower()
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def require_local_request(request: Request) -> None:
    """Allow only requests made over a loopback client and loopback Host.

    If a browser Origin is present, it must also use the request scheme and a
    loopback host. A missing Origin is allowed for local command-line clients.
    Reverse-proxy forwarded headers are deliberately ignored.
    """
    client_host = request.client.host if request.client else None
    if not _is_loopback(client_host):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This local administration endpoint is available only on this machine.",
        )

    host_header = request.headers.get("host", "")
    parsed_host = None
    try:
        parsed_host = urlsplit(f"//{host_header}")
        host_name = parsed_host.hostname
        host_port = parsed_host.port
    except ValueError:
        host_name = None
        host_port = None

    if (
        not _is_loopback(host_name)
        or parsed_host.username is not None
        or parsed_host.password is not None
        or parsed_host.path
        or parsed_host.query
        or parsed_host.fragment
        or (host_port is not None and not 1 <= host_port <= 65535)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This local administration endpoint is available only on this machine.",
        )

    origin_header = request.headers.get("origin")
    if origin_header:
        try:
            origin = urlsplit(origin_header)
            origin_port = origin.port
        except ValueError:
            origin = None
            origin_port = None
        if (
            origin is None
            or origin.scheme != request.url.scheme
            or not _is_loopback(origin.hostname)
            or origin.username is not None
            or origin.password is not None
            or origin.path
            or origin.query
            or origin.fragment
            or (origin_port is not None and not 1 <= origin_port <= 65535)
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="The request origin is not allowed for local administration.",
            )
