"""Persistent MySQL 8 repository for AI workflow controls & kill switches."""

from __future__ import annotations

from typing import Protocol

from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.agent.autonomy_policy import (
    AutonomyLevel,
    WorkflowControlPolicy,
    WorkflowControlState,
)

UPSERT_CONTROL_SQL = text(
    """
    INSERT INTO workflow_controls (
        tenant_id, workflow_code, autonomy_level, control_state,
        reason_note, updated_by_user_id
    ) VALUES (
        :tenant_id, :workflow_code, :autonomy_level, :control_state,
        :reason_note, :updated_by_user_id
    )
    ON DUPLICATE KEY UPDATE
        autonomy_level = VALUES(autonomy_level),
        control_state = VALUES(control_state),
        reason_note = VALUES(reason_note),
        updated_by_user_id = VALUES(updated_by_user_id),
        updated_at = CURRENT_TIMESTAMP(3)
    """
)

LIST_CONTROLS_SQL = text(
    "SELECT * FROM workflow_controls WHERE tenant_id = :tenant_id"
)


class WorkflowControlsRepository(Protocol):
    def upsert_control(
        self, *, tenant_id: int, policy: WorkflowControlPolicy, updated_by_user_id: int
    ) -> None: ...
    def list_controls(self, *, tenant_id: int) -> dict[str, WorkflowControlPolicy]: ...


class MySQLWorkflowControlsRepository:
    """Persistent DB-backed kill-switch store (no single-worker process-local SPOF)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert_control(
        self, *, tenant_id: int, policy: WorkflowControlPolicy, updated_by_user_id: int
    ) -> None:
        self._session.execute(
            UPSERT_CONTROL_SQL,
            {
                "tenant_id": tenant_id,
                "workflow_code": policy.workflow_code,
                "autonomy_level": int(policy.autonomy_level),
                "control_state": policy.control_state.value,
                "reason_note": policy.reason_note,
                "updated_by_user_id": updated_by_user_id,
            },
        )

    def list_controls(self, *, tenant_id: int) -> dict[str, WorkflowControlPolicy]:
        rows = self._session.execute(
            LIST_CONTROLS_SQL, {"tenant_id": tenant_id}
        ).mappings().all()
        return {
            str(r["workflow_code"]): WorkflowControlPolicy(
                workflow_code=str(r["workflow_code"]),
                autonomy_level=AutonomyLevel(int(r["autonomy_level"])),
                control_state=WorkflowControlState(str(r["control_state"])),
                reason_note=r.get("reason_note"),
            )
            for r in rows
        }
