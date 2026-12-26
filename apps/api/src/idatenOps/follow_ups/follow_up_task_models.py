"""Internal follow-up task models (never customer-facing messages)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class TaskStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class TaskPriority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


ALLOWED_TASK_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.OPEN: frozenset({TaskStatus.IN_PROGRESS, TaskStatus.COMPLETED, TaskStatus.CANCELLED}),
    TaskStatus.IN_PROGRESS: frozenset({TaskStatus.OPEN, TaskStatus.COMPLETED, TaskStatus.CANCELLED}),
    TaskStatus.COMPLETED: frozenset(),
    TaskStatus.CANCELLED: frozenset(),
}


class FollowUpTaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lead_id: int = Field(gt=0)
    assigned_team_member_id: int | None = Field(default=None, gt=0)
    task_type: str = Field(default="lead_follow_up", max_length=40)
    channel: str = Field(default="unknown", max_length=24)
    title: str = Field(min_length=2, max_length=200)
    task_instructions: str = Field(min_length=2, max_length=4000)
    priority: TaskPriority = TaskPriority.NORMAL
    due_at_utc: datetime


class FollowUpTaskView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    follow_up_task_id: int
    tenant_id: int
    task_code: str
    lead_id: int
    assigned_team_member_id: int | None = None
    source_proposal_id: int | None = None
    task_type: str
    channel: str
    title: str
    task_instructions: str
    priority: TaskPriority
    task_status: TaskStatus
    due_at_utc: datetime
    created_origin: str
    completion_note: str | None = None
    completed_at_utc: datetime | None = None
    is_overdue: bool = False
    is_internal_task_only: bool = True
