"""Extended tenant-scoped audit logging service with human/AI/system attribution.

Preserves audit/trace_recorder.py untouched. Adds structured recording and
querying of business/account/governance actions with full actor attribution.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.auth.auth_models import AuthenticatedActor
from idatenops.infrastructure.logging import sanitize_log_value
from idatenops.tenancy.tenant_context import TenantContext


class AuditEntryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: int = Field(gt=0)
    actor_type: str = Field(pattern="^(human|ai_agent|system|operator)$")
    actor_label: str = Field(min_length=1, max_length=100)
    actor_id: str | None = Field(default=None, max_length=64)
    requesting_user_id: str | None = Field(default=None, max_length=64)
    acting_agent_id: str | None = Field(default=None, max_length=64)
    action_name: str = Field(min_length=1, max_length=120)
    capability_name: str | None = Field(default=None, max_length=80)
    target_type: str = Field(min_length=1, max_length=80)
    target_id: int | None = None
    action_outcome: str = Field(pattern="^(success|rejected|failed|blocked|escalated)$")
    validation_result: str | None = Field(default=None, max_length=32)
    approval_ref: str | None = Field(default=None, max_length=64)
    before_state: dict[str, Any] | None = None
    after_state: dict[str, Any] | None = None
    correlation_uuid: str | None = Field(default=None, max_length=36)
    agent_run_id: int | None = Field(default=None, gt=0)


class AuditRecordView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audit_log_id: int
    tenant_id: int | None = None
    actor_type: str
    actor_label: str
    actor_id: str | None = None
    requesting_user_id: str | None = None
    acting_agent_id: str | None = None
    action_name: str
    capability_name: str | None = None
    target_type: str
    target_id: int | None = None
    action_outcome: str
    validation_result: str | None = None
    approval_ref: str | None = None
    before_state: dict[str, Any] | None = None
    after_state: dict[str, Any] | None = None
    correlation_uuid: str | None = None
    created_at_utc: datetime


class AuditRepository(Protocol):
    def insert(self, entry: AuditEntryCreate) -> int: ...
    def list_for_tenant(
        self,
        *,
        tenant_id: int,
        target_type: str | None = None,
        target_id: int | None = None,
        actor_type: str | None = None,
        limit: int = 50,
    ) -> list[AuditRecordView]: ...


def _sanitize_state(state: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if state is None:
        return None
    return sanitize_log_value("audit_state", dict(state))


def _parse_json(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8")
    if isinstance(raw, str):
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    return None


class MySQLAuditRepository:
    """Parameterized SQLAlchemy repository for extended audit_logs (migration 001+)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def insert(self, entry: AuditEntryCreate) -> int:
        res = self._session.execute(
            text(
                """
                INSERT INTO audit_logs (
                    tenant_id, agent_run_id, actor_type, actor_label, actor_id,
                    requesting_user_id, acting_agent_id, action_name, capability_name,
                    target_type, target_id, action_outcome, validation_result, approval_ref,
                    before_state, after_state, correlation_uuid
                ) VALUES (
                    :tenant_id, :agent_run_id, :actor_type, :actor_label, :actor_id,
                    :requesting_user_id, :acting_agent_id, :action_name, :capability_name,
                    :target_type, :target_id, :action_outcome, :validation_result, :approval_ref,
                    :before_state, :after_state, :correlation_uuid
                )
                """
            ),
            {
                "tenant_id": entry.tenant_id,
                "agent_run_id": entry.agent_run_id,
                "actor_type": entry.actor_type,
                "actor_label": entry.actor_label,
                "actor_id": entry.actor_id,
                "requesting_user_id": entry.requesting_user_id,
                "acting_agent_id": entry.acting_agent_id,
                "action_name": entry.action_name,
                "capability_name": entry.capability_name,
                "target_type": entry.target_type,
                "target_id": entry.target_id,
                "action_outcome": entry.action_outcome,
                "validation_result": entry.validation_result,
                "approval_ref": entry.approval_ref,
                "before_state": json.dumps(_sanitize_state(entry.before_state), allow_nan=False) if entry.before_state is not None else None,
                "after_state": json.dumps(_sanitize_state(entry.after_state), allow_nan=False) if entry.after_state is not None else None,
                "correlation_uuid": entry.correlation_uuid,
            },
        )
        return int(res.lastrowid)

    def list_for_tenant(
        self,
        *,
        tenant_id: int,
        target_type: str | None = None,
        target_id: int | None = None,
        actor_type: str | None = None,
        limit: int = 50,
    ) -> list[AuditRecordView]:
        clauses = ["tenant_id = :tenant_id"]
        params: dict[str, Any] = {"tenant_id": tenant_id, "limit": max(1, min(limit, 200))}
        if target_type:
            clauses.append("target_type = :target_type")
            params["target_type"] = target_type
        if target_id is not None:
            clauses.append("target_id = :target_id")
            params["target_id"] = target_id
        if actor_type:
            clauses.append("actor_type = :actor_type")
            params["actor_type"] = actor_type
        sql = (
            f"SELECT * FROM audit_logs WHERE {' AND '.join(clauses)} "
            "ORDER BY created_at DESC, audit_log_id DESC LIMIT :limit"
        )
        rows = self._session.execute(text(sql), params).mappings().all()
        items: list[AuditRecordView] = []
        for row in rows:
            ts = row["created_at"]
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            items.append(
                AuditRecordView(
                    audit_log_id=int(row["audit_log_id"]),
                    tenant_id=int(row["tenant_id"]) if row.get("tenant_id") is not None else None,
                    actor_type=str(row["actor_type"]),
                    actor_label=str(row["actor_label"]),
                    actor_id=row.get("actor_id"),
                    requesting_user_id=row.get("requesting_user_id"),
                    acting_agent_id=row.get("acting_agent_id"),
                    action_name=str(row["action_name"]),
                    capability_name=row.get("capability_name"),
                    target_type=str(row["target_type"]),
                    target_id=int(row["target_id"]) if row.get("target_id") is not None else None,
                    action_outcome=str(row["action_outcome"]),
                    validation_result=row.get("validation_result"),
                    approval_ref=row.get("approval_ref"),
                    before_state=_parse_json(row.get("before_state")),
                    after_state=_parse_json(row.get("after_state")),
                    correlation_uuid=row.get("correlation_uuid"),
                    created_at_utc=ts,
                )
            )
        return items


class AuditService:
    """High-level audit recorder enforcing actor attribution and PII/secret redaction."""

    def __init__(self, repo: AuditRepository) -> None:
        self._repo = repo

    def record(
        self,
        *,
        ctx: TenantContext,
        action_name: str,
        target_type: str,
        target_id: int | None = None,
        outcome: str = "success",
        capability_name: str | None = None,
        validation_result: str | None = None,
        approval_ref: str | None = None,
        before_state: Mapping[str, Any] | None = None,
        after_state: Mapping[str, Any] | None = None,
        correlation_uuid: str | None = None,
        agent_run_id: int | None = None,
    ) -> int:
        actor: AuthenticatedActor = ctx.actor
        entry = AuditEntryCreate(
            tenant_id=ctx.tenant_id,
            actor_type=actor.actor_type.value,
            actor_label=actor.audit_actor_label,
            actor_id=str(actor.user_id),
            requesting_user_id=(
                str(actor.requesting_user_id)
                if actor.requesting_user_id is not None
                else (str(actor.user_id) if actor.is_human else None)
            ),
            acting_agent_id=actor.acting_agent_code,
            action_name=action_name,
            capability_name=capability_name,
            target_type=target_type,
            target_id=target_id,
            action_outcome=outcome,
            validation_result=validation_result,
            approval_ref=approval_ref,
            before_state=_sanitize_state(before_state),
            after_state=_sanitize_state(after_state),
            correlation_uuid=correlation_uuid,
            agent_run_id=agent_run_id,
        )
        return self._repo.insert(entry)

    def list_events(
        self,
        *,
        ctx: TenantContext,
        target_type: str | None = None,
        target_id: int | None = None,
        actor_type: str | None = None,
        limit: int = 50,
    ) -> list[AuditRecordView]:
        return self._repo.list_for_tenant(
            tenant_id=ctx.tenant_id,
            target_type=target_type,
            target_id=target_id,
            actor_type=actor_type,
            limit=limit,
        )
