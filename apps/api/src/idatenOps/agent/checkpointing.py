"""MySQL-backed LangGraph checkpoint lifecycle helpers.

SQLAlchemy owns the project's MySQL engine and connection pool. The LangGraph
MySQL saver uses a PyMySQL DBAPI connection borrowed from that pool. Business
queries, writes, transactions and trace records continue to use SQLAlchemy.
"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
import sys
from typing import Any, Iterator
from uuid import UUID, uuid4


@dataclass(slots=True)
class MySQLCheckpointResources:
    """Own the saver context for as long as its compiled graph is in use."""

    context_manager: Any
    saver: Any
    executor: ThreadPoolExecutor
    _closed: bool = False

    def close(self) -> None:
        """Return the borrowed connection to SQLAlchemy's pool once."""
        if not self._closed:
            try:
                self.executor.submit(
                    self.context_manager.__exit__, None, None, None
                ).result()
            finally:
                self._closed = True
                self.executor.shutdown(wait=True)


def create_run_uuid() -> str:
    """Return a new UUID used by both agent_runs and LangGraph thread_id."""
    return str(uuid4())


def build_run_input(lead_id: int, run_uuid: str | None = None) -> dict[str, object]:
    """Create a small graph input with a stable UUID for checkpoint resume."""
    if isinstance(lead_id, bool) or not isinstance(lead_id, int) or lead_id <= 0:
        raise ValueError("lead_id must be a positive integer")
    selected_uuid = create_run_uuid() if run_uuid is None else run_uuid
    try:
        selected_uuid = str(UUID(selected_uuid))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("run_uuid must be a valid UUID") from None
    return {"lead_id": lead_id, "run_uuid": selected_uuid}


def build_checkpoint_config(
    run_uuid: str, *, recursion_limit: int = 32
) -> dict[str, object]:
    """Build stable checkpoint config with a bounded graph-step count."""
    if isinstance(recursion_limit, bool) or not isinstance(recursion_limit, int) or recursion_limit < 1:
        raise ValueError("recursion_limit must be a positive integer")
    try:
        stable_uuid = str(UUID(run_uuid))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("run_uuid must be a valid UUID") from None
    return {
        "configurable": {"thread_id": stable_uuid},
        "recursion_limit": recursion_limit,
    }



class AsyncPyMySQLSaverMixin:
    """Adapt the sync saver while keeping its DBAPI connection on one thread.

    The upstream PyMySQL saver exposes sync methods. Savitar's graph has async
    nodes, so LangGraph needs async checkpointer methods. PyMySQL connections
    must not be shared across threads. A single-thread executor owns the
    connection from open through close and serializes every saver operation.
    """

    def __init__(self, connection, executor: ThreadPoolExecutor):
        self._checkpoint_executor = executor
        super().__init__(connection)

    async def _submit(self, method, *args, **kwargs):
        loop = asyncio.get_running_loop()
        call = partial(method, *args, **kwargs)
        return await loop.run_in_executor(self._checkpoint_executor, call)

    async def aget_tuple(self, config):
        return await self._submit(super().get_tuple, config)

    async def alist(
        self, config, *, filter=None, before=None, limit=None
    ) -> AsyncIterator[Any]:
        sync_list = super().list
        rows = await self._submit(
            lambda: list(sync_list(config, filter=filter, before=before, limit=limit))
        )
        for row in rows:
            yield row

    async def aput(self, config, checkpoint, metadata, new_versions):
        return await self._submit(
            super().put, config, checkpoint, metadata, new_versions
        )

    async def aput_writes(self, config, writes, task_id, task_path=""):
        return await self._submit(
            super().put_writes, config, writes, task_id, task_path
        )

    async def adelete_thread(self, thread_id: str) -> None:
        await self._submit(super().delete_thread, thread_id)


def open_mysql_checkpointer() -> MySQLCheckpointResources:
    """Open the MySQL saver on a dedicated thread using SQLAlchemy's pool.

    The saver package supports MySQL 8.0.19+ and PyMySQL. SQLAlchemy owns the
    engine and pool. One executor thread owns the borrowed DBAPI connection
    for its full lifetime, since PyMySQL connections are not thread-safe.
    """
    try:
        from langgraph.checkpoint.mysql.pymysql import PyMySQLSaver
    except ImportError as exc:
        raise RuntimeError(
            "Install the agent extra with langgraph-checkpoint-mysql[pymysql]"
        ) from exc

    from idatenops.infrastructure.database import get_engine

    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="savitar-checkpoint")

    class AsyncSQLAlchemyPyMySQLSaver(AsyncPyMySQLSaverMixin, PyMySQLSaver):
        pass

    @contextmanager
    def saver_scope() -> Iterator[Any]:
        pooled_connection = get_engine().raw_connection()
        dbapi_connection = pooled_connection.driver_connection
        try:
            # The saver package requires autocommit for its setup migrations.
            dbapi_connection.autocommit(True)
            yield AsyncSQLAlchemyPyMySQLSaver(dbapi_connection, executor)
        finally:
            try:
                dbapi_connection.rollback()
            finally:
                try:
                    # Return the connection to SQLAlchemy's pool in its default mode.
                    dbapi_connection.autocommit(False)
                finally:
                    pooled_connection.close()

    def open_on_owner_thread() -> MySQLCheckpointResources:
        context_manager = saver_scope()
        saver = context_manager.__enter__()
        resources = MySQLCheckpointResources(
            context_manager=context_manager,
            saver=saver,
            executor=executor,
        )
        try:
            saver.setup()
        except Exception:
            try:
                context_manager.__exit__(*sys.exc_info())
            finally:
                resources._closed = True
            raise
        return resources

    try:
        return executor.submit(open_on_owner_thread).result()
    except Exception:
        executor.shutdown(wait=True)
        raise
