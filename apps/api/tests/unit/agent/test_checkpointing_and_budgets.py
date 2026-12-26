import uuid
import pytest
from idatenops.agent.checkpointing import build_checkpoint_config, create_run_uuid
from idatenops.agent.budgets import AgentExecutionLimits, AgentExecutionUsage


def test_run_uuid_is_valid_uuid4():
    value = create_run_uuid()
    parsed = uuid.UUID(value)
    assert parsed.version == 4


def test_checkpoint_config_uses_run_uuid_as_thread_id():
    run_uuid = str(uuid.uuid4())
    config = build_checkpoint_config(run_uuid)
    assert config == {"configurable": {"thread_id": run_uuid}, "recursion_limit": 32}


def test_checkpoint_config_rejects_empty_run_id():
    with pytest.raises(ValueError):
        build_checkpoint_config(" ")


def test_usage_within_limits_includes_equal_boundary():
    limits = AgentExecutionLimits(max_tool_calls=2, max_model_calls=3, max_reasoning_steps=4)
    usage = AgentExecutionUsage(tool_calls=2, model_calls=3, reasoning_steps=4)
    assert usage.within(limits) is True


def test_usage_over_any_limit_is_rejected():
    limits = AgentExecutionLimits(max_tool_calls=2, max_model_calls=3, max_reasoning_steps=4)
    usage = AgentExecutionUsage(tool_calls=3, model_calls=1, reasoning_steps=1)
    assert usage.within(limits) is False


def test_negative_execution_limit_is_rejected():
    with pytest.raises(ValueError):
        AgentExecutionLimits(max_tool_calls=-1)


def test_build_run_input_returns_lead_and_stable_uuid():
    from idatenops.agent.checkpointing import build_run_input

    supplied = str(uuid.uuid4())
    result = build_run_input(lead_id=42, run_uuid=supplied)
    assert result == {"lead_id": 42, "run_uuid": supplied}


def test_build_run_input_creates_uuid_when_not_supplied():
    from idatenops.agent.checkpointing import build_run_input

    result = build_run_input(lead_id=42)
    assert result["lead_id"] == 42
    assert uuid.UUID(result["run_uuid"]).version == 4


@pytest.mark.parametrize("lead_id", [0, -1, True, "42"])
def test_build_run_input_rejects_invalid_lead_id(lead_id):
    from idatenops.agent.checkpointing import build_run_input

    with pytest.raises(ValueError):
        build_run_input(lead_id=lead_id)


def test_build_run_input_rejects_invalid_uuid():
    from idatenops.agent.checkpointing import build_run_input

    with pytest.raises(ValueError):
        build_run_input(lead_id=42, run_uuid="not-a-uuid")


def test_checkpoint_state_has_no_raw_customer_or_policy_text_fields():
    from idatenops.agent.checkpoint_state import SavitarCheckpointState

    fields = set(SavitarCheckpointState.__annotations__)
    forbidden = {
        "activity_evidence", "summary_text", "unstructured_note",
        "activity_summary", "policy_text", "prompt", "model_response",
        "proposal_draft", "draft_message",
    }
    assert fields.isdisjoint(forbidden)
    assert "activity_references" in fields
    assert "supporting_activity_ids" in fields


def test_activity_reference_builder_discards_raw_text():
    from idatenops.agent.checkpoint_state import build_activity_references

    raw = [{
        "activity_id": 11,
        "activity_type": "message_received",
        "direction": "inbound",
        "occurred_at_utc": "2026-10-25T10:30:00+00:00",
        "summary_text": "Buyer asks for a test drive",
        "unstructured_note": "Private note",
    }]
    refs = build_activity_references(raw)
    assert refs == [{
        "activity_id": 11,
        "activity_type": "message_received",
        "direction": "inbound",
        "occurred_at_utc": "2026-10-25T10:30:00+00:00",
    }]
    assert "summary_text" not in refs[0]
    assert "unstructured_note" not in refs[0]


def test_activity_reference_builder_rejects_duplicate_ids():
    from idatenops.agent.checkpoint_state import build_activity_references

    item = {
        "activity_id": 11, "activity_type": "call", "direction": "inbound",
        "occurred_at_utc": "2026-10-25T10:30:00+00:00",
    }
    with pytest.raises(ValueError):
        build_activity_references([item, item])


def _install_fake_mysql_saver(monkeypatch, saver_class):
    import sys
    from types import ModuleType

    modules = {
        "langgraph": ModuleType("langgraph"),
        "langgraph.checkpoint": ModuleType("langgraph.checkpoint"),
        "langgraph.checkpoint.mysql": ModuleType("langgraph.checkpoint.mysql"),
        "langgraph.checkpoint.mysql.pymysql": ModuleType(
            "langgraph.checkpoint.mysql.pymysql"
        ),
    }
    for name in ("langgraph", "langgraph.checkpoint", "langgraph.checkpoint.mysql"):
        modules[name].__path__ = []
    modules["langgraph.checkpoint.mysql.pymysql"].PyMySQLSaver = saver_class
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)


def test_open_mysql_checkpointer_uses_sqlalchemy_pool_and_autocommit(monkeypatch):
    from idatenops.agent.checkpointing import open_mysql_checkpointer

    events = []

    class FakeDBAPIConnection:
        def autocommit(self, enabled):
            events.append(("autocommit", enabled))

        def rollback(self):
            events.append("rollback")

    class FakePooledConnection:
        driver_connection = FakeDBAPIConnection()

        def close(self):
            events.append("returned_to_pool")

    class FakeEngine:
        def raw_connection(self):
            events.append("borrowed_from_pool")
            return FakePooledConnection()

    class FakeSaver:
        def __init__(self, connection):
            self.connection = connection

        def setup(self):
            events.append("setup")

    _install_fake_mysql_saver(monkeypatch, FakeSaver)
    import idatenops.infrastructure.database as database
    monkeypatch.setattr(database, "get_engine", lambda: FakeEngine())

    resources = open_mysql_checkpointer()
    assert events == ["borrowed_from_pool", ("autocommit", True), "setup"]
    resources.close()
    resources.close()
    assert events[3:] == ["rollback", ("autocommit", False), "returned_to_pool"]


def test_mysql_checkpointer_setup_failure_returns_connection_to_pool(monkeypatch):
    from idatenops.agent.checkpointing import open_mysql_checkpointer

    events = []

    class FakeDBAPIConnection:
        def autocommit(self, enabled):
            events.append(("autocommit", enabled))

        def rollback(self):
            events.append("rollback")

    class FakePooledConnection:
        driver_connection = FakeDBAPIConnection()

        def close(self):
            events.append("returned_to_pool")

    class FakeEngine:
        def raw_connection(self):
            return FakePooledConnection()

    class FakeSaver:
        def __init__(self, connection):
            self.connection = connection

        def setup(self):
            raise RuntimeError("setup failed")

    _install_fake_mysql_saver(monkeypatch, FakeSaver)
    import idatenops.infrastructure.database as database
    monkeypatch.setattr(database, "get_engine", lambda: FakeEngine())

    with pytest.raises(RuntimeError, match="setup failed"):
        open_mysql_checkpointer()

    assert events == [
        ("autocommit", True), "rollback", ("autocommit", False),
        "returned_to_pool",
    ]


def test_restore_checkpoint_activities_uses_only_saved_ids_and_order():
    from idatenops.agent.checkpoint_state import restore_checkpoint_activities

    refs = [
        {"activity_id": 12, "activity_type": "call", "direction": "inbound",
         "occurred_at_utc": "2026-11-01T10:00:00+00:00"},
        {"activity_id": 11, "activity_type": "message_received", "direction": "inbound",
         "occurred_at_utc": "2026-11-01T09:00:00+00:00"},
    ]
    current = [
        {"activity_id": 13, "lead_id": 7, "activity_type": "internal_note",
         "direction": "internal", "occurred_at_utc": "2026-11-01T11:00:00+00:00"},
        {"activity_id": 11, "lead_id": 7, "activity_type": "message_received",
         "direction": "inbound", "occurred_at_utc": "2026-11-01T09:00:00Z"},
        {"activity_id": 12, "lead_id": 7, "activity_type": "call",
         "direction": "inbound", "occurred_at_utc": "2026-11-01T10:00:00+00:00"},
    ]

    restored = restore_checkpoint_activities(
        lead_id=7, activities=current, activity_references=refs
    )

    assert [item["activity_id"] for item in restored] == [12, 11]


@pytest.mark.parametrize(
    "changes",
    [
        {"remove_id": 11},
        {"wrong_lead_id": 11},
        {"duplicate_id": 11},
        {"change_type": 11},
        {"change_time": 11},
    ],
)
def test_restore_checkpoint_activities_rejects_changed_evidence(changes):
    from idatenops.agent.checkpoint_state import restore_checkpoint_activities

    refs = [
        {"activity_id": 11, "activity_type": "call", "direction": "inbound",
         "occurred_at_utc": "2026-11-01T09:00:00+00:00"},
    ]
    activity = {
        "activity_id": 11, "lead_id": 7, "activity_type": "call",
        "direction": "inbound", "occurred_at_utc": "2026-11-01T09:00:00+00:00",
    }
    rows = [dict(activity)]
    if "remove_id" in changes:
        rows = []
    if "wrong_lead_id" in changes:
        rows[0]["lead_id"] = 8
    if "duplicate_id" in changes:
        rows.append(dict(activity))
    if "change_type" in changes:
        rows[0]["activity_type"] = "message_received"
    if "change_time" in changes:
        rows[0]["occurred_at_utc"] = "2026-11-01T10:00:00+00:00"

    with pytest.raises(ValueError):
        restore_checkpoint_activities(
            lead_id=7, activities=rows, activity_references=refs
        )


def test_async_saver_mixin_runs_sync_methods_in_worker_threads():
    import asyncio

    from idatenops.agent.checkpointing import AsyncPyMySQLSaverMixin

    class FakeSyncSaver:
        def __init__(self, connection):
            self.connection = connection

        def get_tuple(self, config):
            return ("tuple", config)

        def list(self, config, *, filter=None, before=None, limit=None):
            return iter([(config, filter, before, limit)])

        def put(self, config, checkpoint, metadata, new_versions):
            return {"configurable": {"checkpoint_id": checkpoint["id"]}}

        def put_writes(self, config, writes, task_id, task_path=""):
            return (config, writes, task_id, task_path)

        def delete_thread(self, thread_id):
            self.deleted_thread = thread_id

    class FakeAsyncSaver(AsyncPyMySQLSaverMixin, FakeSyncSaver):
        pass

    async def exercise():
        from concurrent.futures import ThreadPoolExecutor

        executor = ThreadPoolExecutor(max_workers=1)
        saver = FakeAsyncSaver(object(), executor)
        config = {"configurable": {"thread_id": "thread-1"}}
        assert await saver.aget_tuple(config) == ("tuple", config)
        listed = [item async for item in saver.alist(config, filter={"x": 1}, limit=2)]
        assert listed == [(config, {"x": 1}, None, 2)]
        assert await saver.aput(config, {"id": "cp-1"}, {}, {}) == {
            "configurable": {"checkpoint_id": "cp-1"}
        }
        assert await saver.aput_writes(config, [("x", 1)], "task-1") == (
            config, [("x", 1)], "task-1", ""
        )
        assert await saver.adelete_thread("thread-1") is None
        assert saver.deleted_thread == "thread-1"
        executor.shutdown(wait=True)

    asyncio.run(exercise())


def test_async_saver_mixin_serializes_shared_connection_access():
    import asyncio
    import threading
    import time

    from idatenops.agent.checkpointing import AsyncPyMySQLSaverMixin

    state = {"active": 0, "max_active": 0}
    state_lock = threading.Lock()

    class FakeSyncSaver:
        def __init__(self, connection):
            self.connection = connection

        def get_tuple(self, config):
            with state_lock:
                state["active"] += 1
                state["max_active"] = max(state["max_active"], state["active"])
            time.sleep(0.02)
            with state_lock:
                state["active"] -= 1
            return config

    class FakeAsyncSaver(AsyncPyMySQLSaverMixin, FakeSyncSaver):
        pass

    async def exercise():
        from concurrent.futures import ThreadPoolExecutor

        executor = ThreadPoolExecutor(max_workers=1)
        saver = FakeAsyncSaver(object(), executor)
        result = await asyncio.gather(
            saver.aget_tuple({"id": 1}),
            saver.aget_tuple({"id": 2}),
        )
        executor.shutdown(wait=True)
        return result

    result = asyncio.run(exercise())
    assert result == [{"id": 1}, {"id": 2}]
    assert state["max_active"] == 1


def test_checkpoint_config_accepts_custom_recursion_limit():
    run_uuid = str(uuid.uuid4())
    assert build_checkpoint_config(run_uuid, recursion_limit=12)["recursion_limit"] == 12


@pytest.mark.parametrize("limit", [0, -1, True, 1.5, "4"])
def test_checkpoint_config_rejects_invalid_recursion_limit(limit):
    with pytest.raises(ValueError):
        build_checkpoint_config(str(uuid.uuid4()), recursion_limit=limit)
