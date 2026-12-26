import asyncio
from types import SimpleNamespace
import uuid

import pytest

from idatenops.agent.checkpointing import MySQLCheckpointResources
from idatenops.agent.runtime import (
    SavitarGraphRuntime,
    SavitarRunAlreadyExists,
    SavitarRunNotFound,
    SavitarRunNotResumable,
    SavitarRuntimeError,
)


class FakeContext:
    def __init__(self):
        self.closed = 0

    def __exit__(self, *args):
        self.closed += 1


class FakeGraph:
    def __init__(self, snapshot=None, result=None):
        self.snapshot = snapshot
        self.result = result or {"status": "completed"}
        self.calls = []

    async def aget_state(self, config):
        self.calls.append(("aget_state", config))
        return self.snapshot

    async def ainvoke(self, graph_input, config=None, **kwargs):
        self.calls.append(("ainvoke", graph_input, config, kwargs))
        return self.result


def resources():
    from concurrent.futures import ThreadPoolExecutor

    context = FakeContext()
    executor = ThreadPoolExecutor(max_workers=1)
    return MySQLCheckpointResources(
        context_manager=context, saver=object(), executor=executor
    ), context


def test_runtime_runs_with_run_uuid_as_checkpoint_thread():
    run_uuid = str(uuid.uuid4())
    graph = FakeGraph()
    checkpoint_resources, context = resources()
    runtime = SavitarGraphRuntime(
        graph=graph, checkpoint_resources=checkpoint_resources
    )

    result = asyncio.run(runtime.run_lead(lead_id=15, run_uuid=run_uuid))

    assert result.run_uuid == run_uuid
    assert result.state == {"status": "completed"}
    assert graph.calls[0][0] == "aget_state"
    assert graph.calls[1][1] == {"lead_id": 15, "run_uuid": run_uuid}
    assert graph.calls[1][2]["configurable"]["thread_id"] == run_uuid
    assert graph.calls[1][3]["durability"] == "sync"
    runtime.close()
    assert context.closed == 1


def test_runtime_rejects_reused_checkpoint_thread():
    graph = FakeGraph(snapshot=SimpleNamespace(values={"status": "completed"}, next=()))
    checkpoint_resources, _ = resources()
    runtime = SavitarGraphRuntime(
        graph=graph, checkpoint_resources=checkpoint_resources
    )

    with pytest.raises(SavitarRunAlreadyExists):
        asyncio.run(runtime.run_lead(lead_id=15, run_uuid=str(uuid.uuid4())))

    assert all(call[0] != "ainvoke" for call in graph.calls)


def test_runtime_resumes_pending_run_without_new_input():
    run_uuid = str(uuid.uuid4())
    graph = FakeGraph(
        snapshot=SimpleNamespace(values={"status": "investigating"}, next=("classify_intent",)),
        result={"status": "completed"},
    )
    checkpoint_resources, _ = resources()
    runtime = SavitarGraphRuntime(
        graph=graph, checkpoint_resources=checkpoint_resources
    )

    result = asyncio.run(runtime.resume_run(run_uuid))

    assert result.run_uuid == run_uuid
    assert graph.calls[-1][0] == "ainvoke"
    assert graph.calls[-1][1] is None
    assert graph.calls[-1][3]["durability"] == "sync"


def test_runtime_rejects_missing_run():
    checkpoint_resources, _ = resources()
    runtime = SavitarGraphRuntime(
        graph=FakeGraph(snapshot=None), checkpoint_resources=checkpoint_resources
    )
    with pytest.raises(SavitarRunNotFound):
        asyncio.run(runtime.resume_run(str(uuid.uuid4())))


def test_runtime_rejects_completed_run():
    checkpoint_resources, _ = resources()
    runtime = SavitarGraphRuntime(
        graph=FakeGraph(snapshot=SimpleNamespace(values={"status": "completed"}, next=())),
        checkpoint_resources=checkpoint_resources,
    )
    with pytest.raises(SavitarRunNotResumable):
        asyncio.run(runtime.resume_run(str(uuid.uuid4())))


def test_runtime_rejects_use_after_close():
    checkpoint_resources, _ = resources()
    runtime = SavitarGraphRuntime(
        graph=FakeGraph(), checkpoint_resources=checkpoint_resources
    )
    runtime.close()
    with pytest.raises(SavitarRuntimeError, match="closed"):
        asyncio.run(runtime.run_lead(lead_id=15))


def test_open_runtime_closes_checkpoint_when_graph_build_fails(monkeypatch):
    import idatenops.agent.runtime as runtime_module

    checkpoint_resources, context = resources()
    monkeypatch.setattr(
        runtime_module,
        "open_mysql_checkpointer",
        lambda: checkpoint_resources,
    )

    def fail_graph_builder(checkpointer):
        assert checkpointer is checkpoint_resources.saver
        raise RuntimeError("graph setup failed")

    with pytest.raises(RuntimeError, match="graph setup failed"):
        asyncio.run(runtime_module.open_savitar_runtime(graph_builder=fail_graph_builder))

    assert context.closed == 1
