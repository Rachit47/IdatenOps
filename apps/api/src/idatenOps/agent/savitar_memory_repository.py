"""Parameterized MySQL 8 repository for two-level Savitar memory."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.agent.savitar_memory_store import MemoryEntryView, MemoryScope

UPSERT_MEMORY_SQL = text(
    """
    INSERT INTO savitar_memory_entries (
        tenant_id, user_id, memory_scope, memory_key, memory_value,
        is_deleted, updated_by_user_id
    ) VALUES (
        :tenant_id, :user_id, :scope, :memory_key, :memory_value,
        FALSE, :updated_by_user_id
    )
    ON DUPLICATE KEY UPDATE
        memory_value = VALUES(memory_value),
        is_deleted = FALSE,
        updated_by_user_id = VALUES(updated_by_user_id),
        updated_at = CURRENT_TIMESTAMP(3)
    """
)

LIST_MEMORY_SQL = text(
    """
    SELECT * FROM savitar_memory_entries
    WHERE tenant_id = :tenant_id
      AND memory_scope = :scope
      AND ((:user_id IS NULL AND user_id IS NULL) OR user_id = :user_id)
      AND is_deleted = FALSE
    ORDER BY memory_key ASC
    """
)

SOFT_DELETE_MEMORY_SQL = text(
    """
    UPDATE savitar_memory_entries
    SET is_deleted = TRUE, updated_at = CURRENT_TIMESTAMP(3)
    WHERE tenant_id = :tenant_id
      AND memory_scope = :scope
      AND ((:user_id IS NULL AND user_id IS NULL) OR user_id = :user_id)
      AND memory_key = :memory_key
      AND is_deleted = FALSE
    """
)


def _row_to_entry(r: Any) -> MemoryEntryView:
    raw = r["memory_value"]
    value = json.loads(raw) if isinstance(raw, str) else dict(raw)
    ts = r.get("updated_at") or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return MemoryEntryView(
        memory_id=int(r["memory_id"]),
        tenant_id=int(r["tenant_id"]),
        user_id=int(r["user_id"]) if r.get("user_id") is not None else None,
        memory_scope=MemoryScope(r["memory_scope"]),
        memory_key=str(r["memory_key"]),
        memory_value=value,
        is_deleted=bool(r["is_deleted"]),
        updated_at_utc=ts,
    )


class MySQLSavitarMemoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert(
        self,
        *,
        tenant_id: int,
        user_id: int | None,
        scope: MemoryScope,
        key: str,
        value: dict[str, Any],
        updated_by_user_id: int,
    ) -> MemoryEntryView:
        self._session.execute(
            UPSERT_MEMORY_SQL,
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "scope": scope.value,
                "memory_key": key,
                "memory_value": json.dumps(value, separators=(",", ":")),
                "updated_by_user_id": updated_by_user_id,
            },
        )
        entries = self.list_entries(tenant_id=tenant_id, user_id=user_id, scope=scope)
        for entry in entries:
            if entry.memory_key == key:
                return entry
        raise RuntimeError("Saved memory entry could not be reloaded.")

    def list_entries(
        self,
        *,
        tenant_id: int,
        user_id: int | None,
        scope: MemoryScope,
    ) -> list[MemoryEntryView]:
        rows = self._session.execute(
            LIST_MEMORY_SQL,
            {"tenant_id": tenant_id, "user_id": user_id, "scope": scope.value},
        ).mappings().all()
        return [_row_to_entry(r) for r in rows]

    def soft_delete(
        self,
        *,
        tenant_id: int,
        user_id: int | None,
        scope: MemoryScope,
        key: str,
    ) -> bool:
        res = self._session.execute(
            SOFT_DELETE_MEMORY_SQL,
            {"tenant_id": tenant_id, "user_id": user_id, "scope": scope.value, "memory_key": key},
        )
        return (res.rowcount or 0) > 0
