"""Small immutable limits and usage counters for bounded agent work."""
from dataclasses import dataclass

@dataclass(frozen=True, slots=True)
class AgentExecutionLimits:
    max_tool_calls: int = 8
    max_model_calls: int = 6
    max_reasoning_steps: int = 10
    def __post_init__(self):
        if min(self.max_tool_calls, self.max_model_calls, self.max_reasoning_steps) < 0:
            raise ValueError("Execution limits cannot be negative")

@dataclass(frozen=True, slots=True)
class AgentExecutionUsage:
    tool_calls: int = 0
    model_calls: int = 0
    reasoning_steps: int = 0
    def within(self, limits: AgentExecutionLimits) -> bool:
        return (self.tool_calls <= limits.max_tool_calls
                and self.model_calls <= limits.max_model_calls
                and self.reasoning_steps <= limits.max_reasoning_steps)
