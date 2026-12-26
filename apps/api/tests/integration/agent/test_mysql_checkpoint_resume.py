"""Live restart/resume test for the MySQL LangGraph checkpointer.

Set IDATENOPS_TEST_DATABASE_URL to an isolated MySQL 8.0.19+ database whose
name ends in `_test`. The test creates the saver tables and removes its thread.
"""
from __future__ import annotations

import asyncio
import os
from typing import NotRequired, TypedDict
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


class TinyGraphState(TypedDict):
    lead_id: int
    run_uuid: str
    step: NotRequired[int]


def _build_graph(checkpointer, calls, *, fail_second):
    from langgraph.graph import END, START, StateGraph

    def first_node(state: TinyGraphState) -> dict[str, int]:
        calls["first"] += 1
        return {"step": state.get("step", 0) + 1}

    def second_node(state: TinyGraphState) -> dict[str, int]:
        calls["second"] += 1
        if fail_second["enabled"]:
            fail_second["enabled"] = False
            raise RuntimeError("simulated process failure")
        return {"step": state["step"] + 1}

    builder = StateGraph(TinyGraphState)
    builder.add_node("first", first_node)
    builder.add_node("second", second_node)
    builder.add_edge(START, "first")
    builder.add_edge("first", "second")
    builder.add_edge("second", END)
    return builder.compile(checkpointer=checkpointer)


def test_mysql_checkpoint_survives_new_runtime_and_resumes_pending_node(monkeypatch):
    database_url = os.getenv("IDATENOPS_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set IDATENOPS_TEST_DATABASE_URL for MySQL checkpoint integration tests")

    url = make_url(database_url)
    if (
        url.drivername != "mysql+pymysql"
        or not url.database
        or not url.database.lower().endswith("_test")
    ):
        pytest.fail("IDATENOPS_TEST_DATABASE_URL must target an isolated MySQL test database")

    pytest.importorskip("langgraph")
    pytest.importorskip("langgraph.checkpoint.mysql.pymysql")

    from idatenops.agent.runtime import SavitarGraphRuntime
    from idatenops.agent.checkpointing import open_mysql_checkpointer
    import idatenops.infrastructure.database as database

    engine = create_engine(database_url, pool_pre_ping=True)
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    run_uuid = str(uuid4())
    runtime_one = None
    runtime_two = None
    saver_two = None

    try:
        resources_one = open_mysql_checkpointer()
        calls_one = {"first": 0, "second": 0}
        fail_second = {"enabled": True}
        graph_one = _build_graph(resources_one.saver, calls_one, fail_second=fail_second)
        runtime_one = SavitarGraphRuntime(
            graph=graph_one, checkpoint_resources=resources_one
        )

        with pytest.raises(RuntimeError, match="simulated process failure"):
            asyncio.run(runtime_one.run_lead(lead_id=701, run_uuid=run_uuid))

        runtime_one.close()
        runtime_one = None

        resources_two = open_mysql_checkpointer()
        saver_two = resources_two.saver
        calls_two = {"first": 0, "second": 0}
        graph_two = _build_graph(
            saver_two, calls_two, fail_second={"enabled": False}
        )
        runtime_two = SavitarGraphRuntime(
            graph=graph_two, checkpoint_resources=resources_two
        )

        result = asyncio.run(runtime_two.resume_run(run_uuid))

        assert result.state["step"] == 2
        assert calls_one == {"first": 1, "second": 1}
        assert calls_two == {"first": 0, "second": 1}
        assert result.run_uuid == run_uuid
    finally:
        if runtime_one is not None:
            runtime_one.close()
        if runtime_two is not None:
            try:
                if saver_two is not None:
                    asyncio.run(saver_two.adelete_thread(run_uuid))
            finally:
                runtime_two.close()
        engine.dispose()
