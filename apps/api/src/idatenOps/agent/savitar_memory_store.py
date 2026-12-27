"""Controlled two-level tenant+user-scoped memory for Agent Savitar.

Level A: Session context (current conversation, selected record, active workflow).
Level B: Persistent business context (dealership preferences, operating rules, UI prefs).
Blocks secrets, passwords, sensitive PII, and hidden reasoning. Supports inspect,
correct, and soft-delete. Business database remains the single source of truth.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from idatenops.infrastructure.errors import ValidationAppError
from idatenops.tenancy.tenant_context import TenantContext


class MemoryScope(StrEnum):
    SESSION = "session"
    BUSINESS = "business"


_FORBIDDEN_KEY_FRAGMENTS = (
    "password",
    "secret",
    "token",
    "api_key",
    "credential",
    "chain_of_thought",
    "hidden_reasoning",
    "raw_prompt",
    "ssn",
    "aadhaar",
    "pan_card",
    "card_number",
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+91[\s-]?)?[6-9]\d{9}(?!\w)")


class MemoryEntryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_id: int
    tenant_id: int
    user_id: int | None = None
    memory_scope: MemoryScope
    memory_key: str
    memory_value: dict[str, Any]
    is_deleted: bool = False
    updated_at_utc: datetime


class SavitarMemoryRepository(Protocol):
    def upsert(
        self,
        *,
        tenant_id: int,
        user_id: int | None,
        scope: MemoryScope,
        key: str,
        value: dict[str, Any],
        updated_by_user_id: int,
    ) -> MemoryEntryView: ...
    def list_entries(
        self,
        *,
        tenant_id: int,
        user_id: int | None,
        scope: MemoryScope,
    ) -> list[MemoryEntryView]: ...
    def soft_delete(
        self,
        *,
        tenant_id: int,
        user_id: int | None,
        scope: MemoryScope,
        key: str,
    ) -> bool: ...


def validate_safe_memory_payload(key: str, value: dict[str, Any]) -> None:
    """Reject keys/values containing secrets, PII, or hidden reasoning."""
    norm_key = key.strip().lower()
    if not norm_key or len(norm_key) > 100:
        raise ValidationAppError("Memory key must be 1 to 100 characters.")
    if any(frag in norm_key for frag in _FORBIDDEN_KEY_FRAGMENTS):
        raise ValidationAppError(f"Memory key '{key}' is prohibited for safety reasons.")

    def _scan(obj: Any, depth: int = 0) -> None:
        if depth > 6:
            raise ValidationAppError("Memory payload nesting exceeds maximum allowed depth (6).")
        if isinstance(obj, dict):
            for k, v in obj.items():
                if any(frag in str(k).lower() for frag in _FORBIDDEN_KEY_FRAGMENTS):
                    raise ValidationAppError(f"Sensitive field '{k}' cannot be stored in AI memory.")
                _scan(v, depth + 1)
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                _scan(item, depth + 1)
        elif isinstance(obj, str):
            if _EMAIL_RE.search(obj) or _PHONE_RE.search(obj):
                raise ValidationAppError("Personal email or phone numbers cannot be stored in AI memory.")

    _scan(value)


class SavitarMemoryStore:
    """Tenant- and user-isolated interface over two-level Savitar memory."""

    def __init__(self, repo: SavitarMemoryRepository) -> None:
        self._repo = repo

    def put_session_context(
        self, ctx: TenantContext, *, key: str, value: dict[str, Any]
    ) -> MemoryEntryView:
        validate_safe_memory_payload(key, value)
        return self._repo.upsert(
            tenant_id=ctx.tenant_id,
            user_id=ctx.actor.user_id,
            scope=MemoryScope.SESSION,
            key=key.strip().lower(),
            value=value,
            updated_by_user_id=ctx.actor.user_id,
        )

    def put_business_context(
        self, ctx: TenantContext, *, key: str, value: dict[str, Any]
    ) -> MemoryEntryView:
        validate_safe_memory_payload(key, value)
        return self._repo.upsert(
            tenant_id=ctx.tenant_id,
            user_id=None,
            scope=MemoryScope.BUSINESS,
            key=key.strip().lower(),
            value=value,
            updated_by_user_id=ctx.actor.user_id,
        )

    def inspect_session(self, ctx: TenantContext) -> list[MemoryEntryView]:
        return [
            e for e in self._repo.list_entries(
                tenant_id=ctx.tenant_id,
                user_id=ctx.actor.user_id,
                scope=MemoryScope.SESSION,
            )
            if not e.is_deleted
        ]

    def inspect_business(self, ctx: TenantContext) -> list[MemoryEntryView]:
        return [
            e for e in self._repo.list_entries(
                tenant_id=ctx.tenant_id,
                user_id=None,
                scope=MemoryScope.BUSINESS,
            )
            if not e.is_deleted
        ]

    def delete_entry(
        self, ctx: TenantContext, *, scope: MemoryScope, key: str
    ) -> bool:
        user_scope = ctx.actor.user_id if scope is MemoryScope.SESSION else None
        return self._repo.soft_delete(
            tenant_id=ctx.tenant_id,
            user_id=user_scope,
            scope=scope,
            key=key.strip().lower(),
        )
