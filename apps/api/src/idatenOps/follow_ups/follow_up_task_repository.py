"""Parameterized MySQL 8 repository for tenant-scoped internal follow-up tasks."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.infrastructure.errors import ConflictError
from idatenops.follow_ups.follow_up_task_models import (
    FollowUpTaskCreate,
    FollowUpTaskView,
    TaskPriority,
    TaskStatus,
)

INSERT_TASK_SQL = text(
    """
    INSERT INTO follow_up_tasks (
        tenant_id, task_code, lead_id, assigned_team_member_id,
        task_type, channel, title, task_instructions,
        priority, task_status, due_at, created_origin
    ) VALUES (
        :tenant_id, :task_code, :lead_id, :assigned_team_member_id,
        :task_type, :channel, :title, :task_instructions,
        :priority, 'open', :due_at, :created_origin
    )
    """
)

GET_TASK_SQL = text(
    "SELECT * FROM follow_up_tasks WHERE tenant_id = :tenant_id AND follow_up_task_id = :task_id"
)

UPDATE_TASK_STATUS_SQL = text(
    """
    UPDATE follow_up_tasks
    SET task_status = :new_status, completion_note = :completion_note, completed_at = :completed_at
    WHERE tenant_id = :tenant_id AND follow_up_task_id = :task_id
    """
)


def _utc_naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _utc_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _row_to_task(r: Any) -> FollowUpTaskView:
    return FollowUpTaskView(
        follow_up_task_id=int(r["follow_up_task_id"]),
        tenant_id=int(r["tenant_id"]),
        task_code=str(r["task_code"]),
        lead_id=int(r["lead_id"]),
        assigned_team_member_id=int(r["assigned_team_member_id"]) if r.get("assigned_team_member_id") is not None else None,
        source_proposal_id=int(r["source_proposal_id"]) if r.get("source_proposal_id") is not None else None,
        task_type=str(r["task_type"]),
        channel=str(r["channel"]),
        title=str(r["title"]),
        task_instructions=str(r["task_instructions"]),
        priority=TaskPriority(r["priority"]),
        task_status=TaskStatus(r["task_status"]),
        due_at_utc=_utc_aware(r["due_at"]) or datetime.now(timezone.utc),
        created_origin=str(r["created_origin"]),
        completion_note=r.get("completion_note"),
        completed_at_utc=_utc_aware(r.get("completed_at")),
    )


class MySQLFollowUpTaskRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_task(
        self,
        *,
        tenant_id: int,
        task_code: str,
        data: FollowUpTaskCreate,
        created_origin: str,
    ) -> FollowUpTaskView:
        res = self._session.execute(
            INSERT_TASK_SQL,
            {
                "tenant_id": tenant_id,
                "task_code": task_code,
                "lead_id": data.lead_id,
                "assigned_team_member_id": data.assigned_team_member_id,
                "task_type": data.task_type,
                "channel": data.channel,
                "title": data.title,
                "task_instructions": data.task_instructions,
                "priority": data.priority.value,
                "due_at": _utc_naive(data.due_at_utc),
                "created_origin": created_origin,
            },
        )
        created = self.get_task(tenant_id=tenant_id, task_id=int(res.lastrowid))
        if created is None:
            raise RuntimeError("Inserted follow-up task could not be reloaded.")
        return created

    def get_task(self, *, tenant_id: int, task_id: int) -> FollowUpTaskView | None:
        row = self._session.execute(
            GET_TASK_SQL, {"tenant_id": tenant_id, "task_id": task_id}
        ).mappings().first()
        return _row_to_task(row) if row else None

    def list_tasks(
        self,
        *,
        tenant_id: int,
        task_status: TaskStatus | None = None,
        assigned_team_member_id: int | None = None,
        lead_id: int | None = None,
        limit: int = 50,
    ) -> list[FollowUpTaskView]:
        clauses = ["tenant_id = :tenant_id"]
        params: dict[str, Any] = {"tenant_id": tenant_id, "limit": max(1, min(limit, 200))}
        if task_status is not None:
            clauses.append("task_status = :task_status")
            params["task_status"] = task_status.value
        if assigned_team_member_id is not None:
            clauses.append("assigned_team_member_id = :assignee_id")
            params["assignee_id"] = assigned_team_member_id
        if lead_id is not None:
            clauses.append("lead_id = :lead_id")
            params["lead_id"] = lead_id
        rows = self._session.execute(
            text(
                f"SELECT * FROM follow_up_tasks WHERE {' AND '.join(clauses)} "
                "ORDER BY due_at ASC, follow_up_task_id ASC LIMIT :limit"
            ),
            params,
        ).mappings().all()
        return [_row_to_task(r) for r in rows]

    def update_status(
        self,
        *,
        tenant_id: int,
        task_id: int,
        new_status: TaskStatus,
        completion_note: str | None = None,
        completed_at_utc: datetime | None = None,
        expected_status: TaskStatus | None = None,
    ) -> FollowUpTaskView:
        params: dict[str, Any] = {
            "tenant_id": tenant_id,
            "task_id": task_id,
            "new_status": new_status.value,
            "completion_note": completion_note,
            "completed_at": _utc_naive(completed_at_utc),
        }
        if expected_status is not None:
            params["expected_status"] = expected_status.value
            res = self._session.execute(
                text(
                    "UPDATE follow_up_tasks "
                    "SET task_status = :new_status, completion_note = :completion_note, "
                    "completed_at = :completed_at "
                    "WHERE tenant_id = :tenant_id AND follow_up_task_id = :task_id "
                    "AND task_status = :expected_status"
                ),
                params,
            )
            if (res.rowcount or 0) != 1:
                raise ConflictError(
                    "Follow-up task status changed concurrently; please refresh and retry.",
                    error_code="task_state_conflict",
                )
        else:
            self._session.execute(UPDATE_TASK_STATUS_SQL, params)
        updated = self.get_task(tenant_id=tenant_id, task_id=task_id)
        if updated is None:
            raise RuntimeError("Updated follow-up task could not be reloaded.")
        return updated
