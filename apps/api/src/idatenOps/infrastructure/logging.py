"""Structured JSON logging with request context and deterministic redaction.

Never logs passwords, tokens, API keys, cookies, raw prompts, or customer PII.
"""

from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

# Request/execution-scoped context fields attached to every structured log line.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)
tenant_id_var: ContextVar[int | None] = ContextVar("tenant_id", default=None)
actor_type_var: ContextVar[str | None] = ContextVar("actor_type", default=None)
actor_id_var: ContextVar[str | None] = ContextVar("actor_id", default=None)
agent_run_id_var: ContextVar[str | None] = ContextVar("agent_run_id", default=None)

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;\"']+"),
    re.compile(r"(?i)((?:password|passwd|pwd|secret|token|api[_-]?key|cookie|set-cookie)\s*[:=]\s*[\"']?)[^\s,;\"']+"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
)
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_PATTERN = re.compile(r"(?<!\w)(?:\+91[\s-]?)?[6-9]\d{9}(?!\w)")
_REDACTED = "[REDACTED]"
_MAX_LOG_MESSAGE_LEN = 2000

_SENSITIVE_EXTRA_KEYS = frozenset({
    "password",
    "password_hash",
    "secret",
    "token",
    "access_token",
    "refresh_token",
    "api_key",
    "authorization",
    "cookie",
    "raw_prompt",
    "prompt",
    "unstructured_note",
    "draft_message",
    "email",
    "phone",
    "mobile",
    "hidden_reasoning",
    "chain_of_thought",
    "recipient_handle",
    "original_filename",
    "pan",
    "aadhaar",
    "license_number",
    "dl_number",
    "passport",
    "vin",
    "registration_number",
    "otp",
    "client_secret",
    "private_key",
    "webhook_secret",
    "smtp_password",
    "bank_account",
    "card_number",
})


def redact_sensitive_text(value: str) -> str:
    """Mask obvious secrets, bearer tokens, JWTs, emails, and phone numbers."""
    text = value
    for pattern in _SECRET_PATTERNS:
        if pattern.groups >= 1:
            text = pattern.sub(rf"\1{_REDACTED}", text)
        else:
            text = pattern.sub(_REDACTED, text)
    text = _EMAIL_PATTERN.sub("[EMAIL]", text)
    text = _PHONE_PATTERN.sub("[PHONE]", text)
    if len(text) > _MAX_LOG_MESSAGE_LEN:
        text = text[:_MAX_LOG_MESSAGE_LEN] + "...[TRUNCATED]"
    return text


def sanitize_log_value(key: str, value: Any) -> Any:
    """Redact sensitive mapping keys recursively before serializing to JSON."""
    if key.lower() in _SENSITIVE_EXTRA_KEYS:
        return _REDACTED
    if isinstance(value, str):
        return redact_sensitive_text(value)
    if isinstance(value, dict):
        return {str(k): sanitize_log_value(str(k), v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_log_value(key, item) for item in value[:50]]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return redact_sensitive_text(str(value))


class StructuredJsonFormatter(logging.Formatter):
    """Emit single-line JSON log entries with safe context metadata."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
            "request_id": request_id_var.get(),
            "correlation_id": correlation_id_var.get(),
            "tenant_id": tenant_id_var.get(),
            "actor_type": actor_type_var.get(),
            "actor_id": actor_id_var.get(),
            "agent_run_id": agent_run_id_var.get(),
        }
        extra_fields = getattr(record, "structured_fields", None)
        if isinstance(extra_fields, dict):
            payload["fields"] = {
                str(k): sanitize_log_value(str(k), v)
                for k, v in extra_fields.items()
            }
        if record.exc_info and record.exc_info[0] is not None:
            # Log exception type only, never full locals or raw SQL parameters.
            payload["error_type"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_logging(*, level: str = "INFO", json_format: bool = True) -> None:
    """Configure root logging safely without duplicating handlers."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not json_format:
        if not root.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(
                logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
            )
            root.handlers = [handler]
        return
    if any(isinstance(h.formatter, StructuredJsonFormatter) for h in root.handlers):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(StructuredJsonFormatter())
    root.handlers = [handler]


def bind_log_context(
    *,
    request_id: str | None = None,
    correlation_id: str | None = None,
    tenant_id: int | None = None,
    actor_type: str | None = None,
    actor_id: str | None = None,
    agent_run_id: str | None = None,
) -> dict[str, Any]:
    """Bind context variables and return reset tokens."""
    tokens: dict[str, Any] = {}
    if request_id is not None:
        tokens["request_id"] = request_id_var.set(request_id)
    if correlation_id is not None:
        tokens["correlation_id"] = correlation_id_var.set(correlation_id)
    if tenant_id is not None:
        tokens["tenant_id"] = tenant_id_var.set(tenant_id)
    if actor_type is not None:
        tokens["actor_type"] = actor_type_var.set(actor_type)
    if actor_id is not None:
        tokens["actor_id"] = actor_id_var.set(actor_id)
    if agent_run_id is not None:
        tokens["agent_run_id"] = agent_run_id_var.set(agent_run_id)
    return tokens


def reset_log_context(tokens: dict[str, Any]) -> None:
    """Restore context variables using tokens returned by bind_log_context."""
    mapping = {
        "request_id": request_id_var,
        "correlation_id": correlation_id_var,
        "tenant_id": tenant_id_var,
        "actor_type": actor_type_var,
        "actor_id": actor_id_var,
        "agent_run_id": agent_run_id_var,
    }
    for key, token in tokens.items():
        mapping[key].reset(token)
