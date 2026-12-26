"""Tests for Agent Savitar's allowlisted tool registry and executor."""

from unittest.mock import Mock

from pydantic import BaseModel, ConfigDict, Field

from idatenops.agent.tools.registry import AgentTool, ToolRegistry


class ReadInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    record_id: int = Field(gt=0)


class ReadOutput(BaseModel):
    record_id: int
    status: str


def make_registry(handler):
    return ToolRegistry([
        AgentTool(
            name="read_record",
            description="Read one record by its positive ID.",
            input_model=ReadInput,
            handler=handler,
        )
    ])


def test_registry_exports_ollama_function_definition():
    registry = make_registry(Mock())

    definitions = registry.definitions()

    assert len(definitions) == 1
    function = definitions[0]["function"]
    assert function["name"] == "read_record"
    assert function["parameters"]["additionalProperties"] is False
    assert function["parameters"]["required"] == ["record_id"]


def test_registry_rejects_duplicate_tool_names():
    registry = make_registry(Mock())
    duplicate = AgentTool(
        name="read_record",
        description="A duplicate tool.",
        input_model=ReadInput,
        handler=Mock(),
    )

    try:
        registry.register(duplicate)
    except ValueError as exc:
        assert "already registered" in str(exc)
    else:
        raise AssertionError("Duplicate tool name should be rejected")


def test_executor_rejects_unknown_tool():
    registry = make_registry(Mock())

    result = registry.execute(
        tool_name="run_sql",
        arguments={"query": "SELECT * FROM prospects"},
        session=Mock(),
    )

    assert result.success is False
    assert result.error_code == "unknown_tool"


def test_executor_rejects_invalid_or_extra_arguments():
    handler = Mock()
    registry = make_registry(handler)

    result = registry.execute(
        tool_name="read_record",
        arguments={"record_id": -1, "extra": "not allowed"},
        session=Mock(),
    )

    assert result.success is False
    assert result.error_code == "invalid_arguments"
    handler.assert_not_called()


def test_executor_rejects_string_for_strict_integer():
    handler = Mock()
    registry = make_registry(handler)

    result = registry.execute(
        tool_name="read_record",
        arguments={"record_id": "12"},
        session=Mock(),
    )

    assert result.success is False
    assert result.error_code == "invalid_arguments"
    handler.assert_not_called()


def test_executor_runs_valid_tool_and_converts_model_result():
    handler = Mock(return_value=ReadOutput(record_id=12, status="found"))
    registry = make_registry(handler)
    session = Mock()

    result = registry.execute(
        tool_name="read_record",
        arguments={"record_id": 12},
        session=session,
    )

    assert result.success is True
    assert result.error_code is None
    assert result.result == {"record_id": 12, "status": "found"}
    handler.assert_called_once()
    assert handler.call_args.args == (session, ReadInput(record_id=12))


def test_executor_hides_handler_exception_details():
    handler = Mock(side_effect=RuntimeError("private database connection string"))
    registry = make_registry(handler)

    result = registry.execute(
        tool_name="read_record",
        arguments={"record_id": 12},
        session=Mock(),
    )

    assert result.success is False
    assert result.error_code == "tool_execution_failed"
    assert "private database" not in str(result)


def test_default_registry_contains_approved_read_only_tools():
    from idatenops.agent.tools.registry import build_default_tool_registry

    definitions = build_default_tool_registry().definitions()

    assert [item["function"]["name"] for item in definitions] == [
        "get_lead_activity_history",
        "get_lead_proposal_context",
    ]
    for definition in definitions:
        description = definition["function"]["description"].lower()
        assert "read" in description
        assert "does not" in description or "never" in description


def test_executor_handles_non_string_tool_name_safely():
    registry = make_registry(Mock())

    result = registry.execute(
        tool_name=["read_record"],
        arguments={"record_id": 1},
        session=Mock(),
    )

    assert result.success is False
    assert result.error_code == "unknown_tool"


def test_proposal_context_tool_is_typed_and_read_only(monkeypatch):
    from datetime import datetime, timezone

    from idatenops.agent.models import LeadIntent
    from idatenops.agent.tools import proposal_context_tool
    from idatenops.agent.tools.registry import build_default_tool_registry
    from idatenops.agent.proposal_context import TrustedProposalFacts

    class FakeProvider:
        def __init__(self, session_scope_factory):
            self.session_scope_factory = session_scope_factory

        def load_for_lead(self, *, lead_id, supporting_activity_ids, intent):
            assert lead_id == 12
            assert supporting_activity_ids == [101]
            assert intent is LeadIntent.FOLLOW_UP
            return TrustedProposalFacts(
                lead_id=12,
                recorded_activity_ids=(101,),
                supporting_activity_ids=(101,),
                latest_intent=LeadIntent.FOLLOW_UP,
                contact_permission="unknown",
                eligible_assignee_ids=(8,),
                as_of_utc=datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc),
            )

    monkeypatch.setattr(
        proposal_context_tool,
        "MySQLProposalContextProvider",
        FakeProvider,
    )
    registry = build_default_tool_registry()
    result = registry.execute(
        tool_name="get_lead_proposal_context",
        arguments={
            "lead_id": 12,
            "supporting_activity_ids": [101],
            "intent": "follow_up",
        },
        session=object(),
    )

    assert result.success is True
    assert result.result["contact_permission"] == "unknown"
    assert result.result["eligible_assignee_ids"] == [8]
    assert result.result["latest_intent"] == "follow_up"


def test_proposal_context_tool_rejects_invalid_intent_before_handler():
    from idatenops.agent.tools.registry import build_default_tool_registry

    result = build_default_tool_registry().execute(
        tool_name="get_lead_proposal_context",
        arguments={
            "lead_id": 12,
            "supporting_activity_ids": [101],
            "intent": "send_customer_message",
        },
        session=object(),
    )

    assert result.success is False
    assert result.error_code == "invalid_arguments"


def test_executor_rejects_oversized_tool_output():
    from idatenops.agent.tools.registry import MAX_TOOL_OUTPUT_BYTES

    registry = make_registry(lambda session, request: {"note": "x" * MAX_TOOL_OUTPUT_BYTES})
    result = registry.execute(
        tool_name="read_record",
        arguments={"record_id": 12},
        session=Mock(),
    )
    assert result.success is False
    assert result.error_code == "tool_output_too_large"
    assert result.result is None


def test_executor_rejects_non_json_finite_tool_output():
    registry = make_registry(lambda session, request: {"score": float("nan")})
    result = registry.execute(
        tool_name="read_record",
        arguments={"record_id": 12},
        session=Mock(),
    )
    assert result.success is False
    assert result.error_code == "invalid_tool_output"
