"""Internal follow-up task service with overdue detection and workload views.

An internal task is strictly a staff work item. It never sends a customer message.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol
from uuid import uuid4

from idatenops.audit.audit_service import AuditService
from idatenops.follow_ups.follow_up_task_models import (
    ALLOWED_TASK_TRANSITIONS,
    FollowUpTaskCreate,
    FollowUpTaskView,
    TaskStatus,
)
from idatenops.infrastructure.errors import NotFoundError, ValidationAppError
from idatenops.tenancy.tenant_context import TenantContext


class FollowUpTaskRepository(Protocol):
    def create_task(
        self,
        *,
        tenant_id: int,
        task_code: str,
        data: FollowUpTaskCreate,
        created_origin: str,
    ) -> FollowUpTaskView: ...
    def get_task(self, *, tenant_id: int, task_id: int) -> FollowUpTaskView | None: ...
    def list_tasks(
        self,
        *,
        tenant_id: int,
        task_status: TaskStatus | None = None,
        assigned_team_member_id: int | None = None,
        lead_id: int | None = None,
        limit: int = 50,
    ) -> list[FollowUpTaskView]: ...
    def update_status(
        self,
        *,
        tenant_id: int,
        task_id: int,
        new_status: TaskStatus,
        completion_note: str | None = None,
        completed_at_utc: datetime | None = None,
    ) -> FollowUpTaskView: ...


def _ensure_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _mark_overdue(task: FollowUpTaskView, now: datetime) -> FollowUpTaskView:
    overdue = (
        task.task_status in {TaskStatus.OPEN, TaskStatus.IN_PROGRESS}
        and _ensure_aware(task.due_at_utc) < now
    )
    return task.model_copy(update={"is_overdue": overdue})


class FollowUpTaskService:
    def __init__(
        self,
        repo: FollowUpTaskRepository,
        *,
        audit_service: AuditService | None = None,
    ) -> None:
        self._repo = repo
        self._audit = audit_service

    def create_task(
        self,
        ctx: TenantContext,
        data: FollowUpTaskCreate,
        *,
        created_origin: str = "operator",
    ) -> FollowUpTaskView:
        if data.due_at_utc.tzinfo is None or data.due_at_utc.utcoffset() is None:
            raise ValidationAppError("due_at_utc must include timezone information.")
        code = f"TASK-{uuid4().hex[:10].upper()}"
        created = self._repo.create_task(
            tenant_id=ctx.tenant_id,
            task_code=code,
            data=data,
            created_origin=created_origin,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="follow_up_task_created",
                target_type="follow_up_task",
                target_id=created.follow_up_task_id,
                after_state={"task_code": created.task_code, "lead_id": data.lead_id, "origin": created_origin},
            )
        return _mark_overdue(created, datetime.now(timezone.utc))

    def list_tasks(
        self,
        ctx: TenantContext,
        *,
        task_status: TaskStatus | None = None,
        assigned_team_member_id: int | None = None,
        lead_id: int | None = None,
        overdue_only: bool = False,
        now_utc: datetime | None = None,
        limit: int = 50,
    ) -> list[FollowUpTaskView]:
        now = _ensure_aware(now_utc or datetime.now(timezone.utc))
        tasks = self._repo.list_tasks(
            tenant_id=ctx.tenant_id,
            task_status=task_status,
            assigned_team_member_id=assigned_team_member_id,
            lead_id=lead_id,
            limit=max(1, min(limit, 200)),
        )
        enriched = [_mark_overdue(t, now) for t in tasks]
        if overdue_only:
            return [t for t in enriched if t.is_overdue]
        return enriched

    def transition_status(
        self,
        ctx: TenantContext,
        *,
        task_id: int,
        new_status: TaskStatus,
        completion_note: str | None = None,
        now_utc: datetime | None = None,
    ) -> FollowUpTaskView:
        existing = self._repo.get_task(tenant_id=ctx.tenant_id, task_id=task_id)
        if existing is None:
            raise NotFoundError("Follow-up task not found.")
        ctx.assert_record_tenant(existing.tenant_id)
        if new_status is existing.task_status:
            return existing
        if new_status not in ALLOWED_TASK_TRANSITIONS[existing.task_status]:
            raise ValidationAppError(
                f"Cannot transition task from '{existing.task_status.value}' to '{new_status.value}'."
            )
        now = _ensure_aware(now_utc or datetime.now(timezone.utc))
        completed_at = now if new_status is TaskStatus.COMPLETED else None
        updated = self._repo.update_status(
            tenant_id=ctx.tenant_id,
            task_id=task_id,
            new_status=new_status,
            completion_note=completion_note.strip() if completion_note else None,
            completed_at_utc=completed_at,
            expected_status=existing.task_status,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="follow_up_task_status_changed",
                target_type="follow_up_task",
                target_id=task_id,
                before_state={"task_status": existing.task_status.value},
                after_state={"task_status": new_status.value},
            )
        return _mark_overdue(updated, now)

    def workload_summary(
        self, ctx: TenantContext, *, now_utc: datetime | None = None
    ) -> dict[int | None, dict[str, int]]:
        """Group active and overdue internal tasks by assigned team member."""
        now = _ensure_aware(now_utc or datetime.now(timezone.utc))
        tasks = self.list_tasks(ctx, now_utc=now, limit=200)
        summary: dict[int | None, dict[str, int]] = {}
        for task in tasks:
            if task.task_status not in {TaskStatus.OPEN, TaskStatus.IN_PROGRESS}:
                continue
            bucket = summary.setdefault(task.assigned_team_member_id, {"open": 0, "overdue": 0})
            bucket["open"] += 1
            if task.is_overdue:
                bucket["overdue"] += 1
        return summary
