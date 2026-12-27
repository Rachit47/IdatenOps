"""Unit tests for internal FollowUpTaskService."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.follow_ups.follow_up_task_models import (
    FollowUpTaskCreate,
    FollowUpTaskView,
    TaskPriority,
    TaskStatus,
)
from idatenops.follow_ups.follow_up_task_service import FollowUpTaskService
from idatenops.infrastructure.errors import ValidationAppError
from idatenops.tenancy.tenant_context import TenantContext


def test_follow_up_tasks_overdue_and_workload():
    class FakeTaskRepo:
        def __init__(self): self.tasks = {}
        def create_task(self, *, tenant_id, task_code, data, created_origin):
            t = FollowUpTaskView(
                follow_up_task_id=len(self.tasks) + 1, tenant_id=tenant_id, task_code=task_code,
                lead_id=data.lead_id, assigned_team_member_id=data.assigned_team_member_id,
                task_type=data.task_type, channel=data.channel, title=data.title,
                task_instructions=data.task_instructions, priority=data.priority,
                task_status=TaskStatus.OPEN, due_at_utc=data.due_at_utc, created_origin=created_origin,
            )
            self.tasks[t.follow_up_task_id] = t
            return t
        def get_task(self, *, tenant_id, task_id):
            t = self.tasks.get(task_id)
            return t if t and t.tenant_id == tenant_id else None
        def list_tasks(self, *, tenant_id, task_status=None, assigned_team_member_id=None, lead_id=None, limit=50):
            return [t for t in self.tasks.values() if t.tenant_id == tenant_id]
        def update_status(self, *, tenant_id, task_id, new_status, completion_note=None, completed_at_utc=None, expected_status=None):
            t = self.tasks[task_id].model_copy(update={"task_status": new_status, "completed_at_utc": completed_at_utc})
            self.tasks[task_id] = t
            return t

    now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    ctx = TenantContext(
        tenant_id=10,
        actor=AuthenticatedActor(
            user_id=1, tenant_id=10, identity_type=IdentityType.DEALERSHIP_OWNER,
            email="o@dealer.test", display_name="Owner",
        ),
    )
    svc = FollowUpTaskService(FakeTaskRepo())
    t = svc.create_task(
        ctx,
        FollowUpTaskCreate(
            lead_id=1, assigned_team_member_id=5, title="Call buyer",
            task_instructions="Internal follow-up only", priority=TaskPriority.HIGH,
            due_at_utc=now - timedelta(hours=2),
        ),
    )
    assert t.is_internal_task_only is True
    assert len(svc.list_tasks(ctx, overdue_only=True, now_utc=now)) == 1
    assert svc.workload_summary(ctx, now_utc=now)[5] == {"open": 1, "overdue": 1}
    done = svc.transition_status(ctx, task_id=t.follow_up_task_id, new_status=TaskStatus.COMPLETED, now_utc=now)
    assert done.completed_at_utc == now
    with pytest.raises(ValidationAppError):
        svc.transition_status(ctx, task_id=t.follow_up_task_id, new_status=TaskStatus.OPEN, now_utc=now)
