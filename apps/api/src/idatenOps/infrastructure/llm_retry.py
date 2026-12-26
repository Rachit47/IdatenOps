"""Bounded retries for explicitly transient LLM provider failures."""
from __future__ import annotations

import random
import time
from collections.abc import Callable
from typing import TypeVar

from idatenops.infrastructure.llm_provider import (
    LLMProvider,
    TransientLLMProviderError,
)
from idatenops.infrastructure.workflow_deadline import (
    WorkflowDeadlineExceeded,
    current_workflow_deadline,
)

T = TypeVar("T")


class RetryingLLMProvider:
    """Wrap an LLM provider with bounded exponential backoff and full jitter."""

    def __init__(
        self,
        provider: LLMProvider,
        *,
        max_attempts: int = 3,
        base_delay_seconds: float = 1.0,
        max_delay_seconds: float = 8.0,
        sleep: Callable[[float], None] = time.sleep,
        random_value: Callable[[], float] = random.random,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if base_delay_seconds < 0 or max_delay_seconds < base_delay_seconds:
            raise ValueError("Retry delay bounds are invalid")
        self._provider = provider
        self._max_attempts = max_attempts
        self._base_delay = base_delay_seconds
        self._max_delay = max_delay_seconds
        self._sleep = sleep
        self._random = random_value
        self.provider_name = getattr(provider, "provider_name", "unknown")
        self.model = getattr(provider, "model", "")

    def generate_structured(self, *, messages, response_schema) -> str:
        for attempt in range(1, self._max_attempts + 1):
            deadline = current_workflow_deadline()
            if deadline is not None:
                deadline.require_time_remaining()
            try:
                return self._provider.generate_structured(
                    messages=messages, response_schema=response_schema
                )
            except TransientLLMProviderError as exc:
                if attempt >= self._max_attempts:
                    raise
                cap = min(self._max_delay, self._base_delay * (2 ** (attempt - 1)))
                delay = cap * min(1.0, max(0.0, self._random()))
                if exc.retry_after_seconds is not None:
                    if exc.retry_after_seconds > self._max_delay:
                        raise
                    delay = max(delay, exc.retry_after_seconds)
                if deadline is not None and delay >= deadline.require_time_remaining():
                    raise WorkflowDeadlineExceeded(
                        "The Agent Savitar workflow deadline expired before retry"
                    ) from exc
                self._sleep(delay)
        raise AssertionError("Retry loop exited unexpectedly")
