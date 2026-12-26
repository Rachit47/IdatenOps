"""Allowlisted, validated execution of Agent Savitar's tools."""

from dataclasses import dataclass
import json
import re
from typing import Any, Callable

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from idatenops.infrastructure.workflow_deadline import (
    WorkflowDeadlineExceeded,
    current_workflow_deadline,
)


ToolHandler = Callable[[Session, Any], Any]
MAX_TOOL_OUTPUT_BYTES = 256 * 1024


@dataclass(frozen=True)
class ToolExecutionResult:
    """Safe result returned by the tool executor."""

    tool_name: str
    success: bool
    result: Any = None
    error_code: str | None = None


@dataclass(frozen=True)
class AgentTool:
    """A named tool, its public description, input model, and handler."""

    name: str
    description: str
    input_model: type[BaseModel]
    handler: ToolHandler

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", self.name):
            raise ValueError("Tool name must use lowercase letters, digits, and underscores")
        if not self.description.strip():
            raise ValueError("Tool description must not be empty")
        if not isinstance(self.input_model, type) or not issubclass(
            self.input_model, BaseModel
        ):
            raise TypeError("Tool input_model must be a Pydantic model")
        if not callable(self.handler):
            raise TypeError("Tool handler must be callable")

    def to_ollama_definition(self) -> dict[str, object]:
        """Return the function definition expected by Ollama's chat API."""
        schema = self.input_model.model_json_schema()
        schema.pop("title", None)
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": schema,
            },
        }


class ToolRegistry:
    """Stores the fixed set of tools that the agent may execute."""

    def __init__(self, tools: list[AgentTool] | None = None) -> None:
        self._tools: dict[str, AgentTool] = {}
        for tool in tools or []:
            self.register(tool)

    def register(self, tool: AgentTool) -> None:
        """Register one tool and reject duplicate names."""
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def definitions(self) -> list[dict[str, object]]:
        """Return tool definitions for the LLM, in registration order."""
        return [tool.to_ollama_definition() for tool in self._tools.values()]

    def execute(
        self,
        *,
        tool_name: str,
        arguments: object,
        session: Session,
    ) -> ToolExecutionResult:
        """Validate and execute one allowlisted tool call.

        Raw handler exceptions and validation details are never returned.
        """
        if not isinstance(tool_name, str):
            return ToolExecutionResult(
                tool_name="<invalid>",
                success=False,
                error_code="unknown_tool",
            )

        tool = self._tools.get(tool_name)
        if tool is None:
            return ToolExecutionResult(
                tool_name=tool_name,
                success=False,
                error_code="unknown_tool",
            )

        if not isinstance(arguments, dict):
            return ToolExecutionResult(
                tool_name=tool_name,
                success=False,
                error_code="invalid_arguments",
            )

        try:
            request = tool.input_model.model_validate(arguments)
        except ValidationError:
            return ToolExecutionResult(
                tool_name=tool_name,
                success=False,
                error_code="invalid_arguments",
            )

        deadline = current_workflow_deadline()
        try:
            if deadline is not None:
                deadline.require_time_remaining()
            result = tool.handler(session, request)
            if deadline is not None:
                deadline.require_time_remaining()
        except WorkflowDeadlineExceeded:
            return ToolExecutionResult(
                tool_name=tool_name,
                success=False,
                error_code="workflow_deadline_exceeded",
            )
        except Exception:
            return ToolExecutionResult(
                tool_name=tool_name,
                success=False,
                error_code="tool_execution_failed",
            )

        try:
            plain_result = _to_plain_data(result)
            encoded_result = json.dumps(
                plain_result, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            ).encode("utf-8")
        except (TypeError, ValueError, OverflowError):
            return ToolExecutionResult(
                tool_name=tool_name, success=False, error_code="invalid_tool_output"
            )

        if len(encoded_result) > MAX_TOOL_OUTPUT_BYTES:
            return ToolExecutionResult(
                tool_name=tool_name, success=False, error_code="tool_output_too_large"
            )

        return ToolExecutionResult(
            tool_name=tool_name,
            success=True,
            result=plain_result,
        )


def _to_plain_data(value: Any) -> Any:
    """Convert supported model results to plain JSON-ready Python data."""
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_to_plain_data(item) for item in value]
    if isinstance(value, tuple):
        return [_to_plain_data(item) for item in value]
    if isinstance(value, dict):
        return {key: _to_plain_data(item) for key, item in value.items()}
    return value


def build_default_tool_registry() -> ToolRegistry:
    """Build the read-only tools currently approved for Savitar."""
    from idatenops.agent.tools.lead_activity_tool import (
        LeadActivityHistoryInput,
        get_lead_activity_history_tool,
    )
    from idatenops.agent.tools.proposal_context_tool import (
        ProposalContextInput,
        get_proposal_context_tool,
    )

    return ToolRegistry([
        AgentTool(
            name="get_lead_activity_history",
            description=(
                "Read recent recorded activity for one lead. "
                "Use this to review buyer requests and prior contact history. "
                "This tool does not change lead data or contact the buyer."
            ),
            input_model=LeadActivityHistoryInput,
            handler=get_lead_activity_history_tool,
        ),
        AgentTool(
            name="get_lead_proposal_context",
            description=(
                "Read current, backend-verified facts for a proposed action. "
                "Returns contact permission, valid staff, suitable listings, "
                "available test-drive combinations and verified activity IDs. "
                "This tool never creates or reserves anything."
            ),
            input_model=ProposalContextInput,
            handler=get_proposal_context_tool,
        ),
    ])
