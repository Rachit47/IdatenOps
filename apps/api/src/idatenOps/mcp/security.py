"""Security boundaries for the local IdatenOps MCP endpoint and client."""

from __future__ import annotations

import ipaddress
import json
from collections.abc import Iterable
from urllib.parse import urlsplit


def is_mcp_enabled_for_environment(app_env: str, enabled_flag: str) -> bool:
    """Enable MCP only in explicitly named local development environments."""

    normalized_env = app_env.strip().lower() if isinstance(app_env, str) else ""
    normalized_flag = (
        enabled_flag.strip().lower() if isinstance(enabled_flag, str) else ""
    )
    return normalized_env in {"local", "development"} and normalized_flag == "true"


class MCPServerURLValidationError(ValueError):
    """Raised when an MCP server URL is outside the trusted URL policy."""


def validate_mcp_server_url(
    server_url: str,
    *,
    allowed_https_hosts: Iterable[str] = (),
) -> str:
    """Validate a configured MCP URL before the client makes a network call.

    Plain HTTP is allowed only for loopback development hosts. Remote hosts
    require HTTPS and an exact hostname entry in the trusted host allowlist.
    The URL must come from trusted application configuration, never an LLM
    argument or user-provided value.
    """

    if not isinstance(server_url, str) or not server_url.strip():
        raise MCPServerURLValidationError("MCP server URL is empty")

    try:
        parsed = urlsplit(server_url.strip())
        hostname = parsed.hostname
        port = parsed.port  # Accessing this also validates the port syntax.
    except ValueError as exc:
        raise MCPServerURLValidationError("MCP server URL is malformed") from exc

    if (
        parsed.scheme not in {"http", "https"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path != "/mcp"
        or parsed.query
        or parsed.fragment
    ):
        raise MCPServerURLValidationError("MCP server URL is not allowed")

    normalized_host = hostname.rstrip(".").lower()
    try:
        is_loopback = ipaddress.ip_address(normalized_host).is_loopback
    except ValueError:
        is_loopback = normalized_host == "localhost"

    if parsed.scheme == "http":
        if not is_loopback:
            raise MCPServerURLValidationError(
                "Plain HTTP is allowed only for loopback MCP servers"
            )
    else:
        trusted_hosts = {
            host.rstrip(".").lower() for host in allowed_https_hosts
        }
        if normalized_host not in trusted_hosts and not is_loopback:
            raise MCPServerURLValidationError(
                "Remote HTTPS MCP host is not in the trusted host allowlist"
            )

    # Keep the parsed port check explicit for clarity and static analysis.
    if port is not None and not 1 <= port <= 65535:
        raise MCPServerURLValidationError("MCP server URL port is invalid")

    return server_url.strip()


def _is_loopback_host(hostname: str | None) -> bool:
    """Return whether a parsed hostname is localhost or a loopback IP."""

    if not hostname:
        return False
    normalized = hostname.rstrip(".").lower()
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _parse_host_header(host_header: str) -> tuple[str, int | None] | None:
    """Parse a Host authority and reject malformed or non-authority values."""

    try:
        parsed = urlsplit(f"//{host_header}")
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return None

    if (
        not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path
        or parsed.query
        or parsed.fragment
        or (port is not None and not 1 <= port <= 65535)
    ):
        return None

    return hostname.rstrip(".").lower(), port


class LocalOnlyMCPMiddleware:
    """Reject MCP HTTP requests that do not come from a loopback IP address.

    This is a development boundary, not a replacement for authentication.
    Remote MCP access must remain disabled until proper user/service auth and
    per-tool authorization are added.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        client = scope.get("client")
        client_host = client[0] if client else None
        raw_headers = scope.get("headers", [])
        host_values: list[bytes] = []
        origin_values: list[bytes] = []
        has_proxy_header = False
        for raw_name, raw_value in raw_headers:
            lower_name = raw_name.lower()
            if lower_name == b"host":
                host_values.append(raw_value)
            elif lower_name == b"origin":
                origin_values.append(raw_value)
            elif lower_name in {b"x-forwarded-for", b"forwarded", b"x-real-ip"}:
                has_proxy_header = True

        # Reject duplicate Host/Origin headers and proxied requests on local-only MCP.
        if (
            has_proxy_header
            or len(host_values) > 1
            or len(origin_values) > 1
        ):
            await self._reject(send)
            return

        host_header = host_values[0].decode("latin-1") if host_values else ""
        origin_header = origin_values[0].decode("latin-1") if origin_values else ""
        parsed_host = _parse_host_header(host_header)
        host_is_loopback = (
            parsed_host is not None and _is_loopback_host(parsed_host[0])
        )

        try:
            client_is_loopback = ipaddress.ip_address(client_host).is_loopback
        except (TypeError, ValueError):
            client_is_loopback = False

        origin_is_valid = True
        if origin_header:
            try:
                origin = urlsplit(origin_header)
                origin_host = origin.hostname
                origin_port = origin.port
                origin_authority_is_valid = (
                    origin.scheme == scope.get("scheme")
                    and _is_loopback_host(origin_host)
                    and origin.username is None
                    and origin.password is None
                    and origin.path == ""
                    and not origin.query
                    and not origin.fragment
                    and (
                        origin_port is None
                        or 1 <= origin_port <= 65535
                    )
                )
                origin_host_matches = (
                    parsed_host is not None
                    and origin_host is not None
                    and origin_host.rstrip(".").lower() == parsed_host[0]
                )
                scheme = origin.scheme
                default_port = 443 if scheme == "https" else 80
                host_port = (
                    parsed_host[1] if parsed_host and parsed_host[1] else default_port
                )
                effective_origin_port = origin_port or default_port
                origin_is_valid = (
                    origin_authority_is_valid
                    and origin_host_matches
                    and effective_origin_port == host_port
                )
            except ValueError:
                origin_is_valid = False

        if client_is_loopback and host_is_loopback and origin_is_valid:
            await self.app(scope, receive, send)
            return

        await self._reject(send)

    @staticmethod
    async def _reject(send) -> None:
        body = json.dumps(
            {"detail": "MCP endpoint is available only from this machine."}
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
