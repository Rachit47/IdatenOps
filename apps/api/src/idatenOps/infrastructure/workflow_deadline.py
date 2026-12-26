"""Per-run monotonic deadline shared across async workflow components."""
from __future__ import annotations

import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from math import isfinite
from typing import Iterator


class WorkflowDeadlineExceeded(TimeoutError):
    """The current workflow exhausted its total time budget."""


@dataclass(frozen=True, slots=True)
class WorkflowDeadline:
    expires_at: float

    @classmethod
    def after(cls, seconds: float) -> "WorkflowDeadline":
        if not isfinite(seconds) or seconds <= 0:
            raise ValueError("Workflow timeout must be a positive finite number")
        return cls(time.monotonic() + seconds)

    def remaining_seconds(self) -> float:
        return max(0.0, self.expires_at - time.monotonic())

    def require_time_remaining(self) -> float:
        remaining = self.remaining_seconds()
        if remaining <= 0:
            raise WorkflowDeadlineExceeded("The Agent Savitar workflow deadline expired")
        return remaining


_current_deadline: ContextVar[WorkflowDeadline | None] = ContextVar(
    "idatenops_workflow_deadline", default=None
)


def current_workflow_deadline() -> WorkflowDeadline | None:
    return _current_deadline.get()


@contextmanager
def use_workflow_deadline(deadline: WorkflowDeadline) -> Iterator[None]:
    token = _current_deadline.set(deadline)
    try:
        yield
    finally:
        _current_deadline.reset(token)


def configured_workflow_timeout_seconds() -> float:
    raw = os.getenv("IDATENOPS_AGENT_WORKFLOW_TIMEOUT_SECONDS", "600")
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError("IDATENOPS_AGENT_WORKFLOW_TIMEOUT_SECONDS must be numeric") from exc
    if not isfinite(value) or not 1 <= value <= 3600:
        raise ValueError("IDATENOPS_AGENT_WORKFLOW_TIMEOUT_SECONDS must be between 1 and 3600")
    return value
