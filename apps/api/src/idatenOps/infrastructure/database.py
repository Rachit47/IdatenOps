"""Shared SQLAlchemy engine and request-scoped database sessions.

MySQL is the source of truth for business data. The engine is created lazily,
so importing the API does not require a running database.
"""

from __future__ import annotations

import os
from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import Session, sessionmaker

from idatenops.infrastructure.settings import get_settings


def _database_url() -> str | URL:
    """Return a valid MySQL connection URL from settings or DB_* env vars."""

    value = get_settings().database_url
    if value:
        if not value.startswith("mysql+pymysql://"):
            raise RuntimeError(
                "IDATENOPS_DATABASE_URL must use the mysql+pymysql driver."
            )
        return value

    # Backward compatibility with component variables used in local .env files.
    password = os.getenv("DB_PASSWORD")
    if password is not None:
        return URL.create(
            drivername="mysql+pymysql",
            username=os.getenv("DB_USER", "root"),
            password=password,
            host=os.getenv("DB_HOST", "127.0.0.1"),
            port=int(os.getenv("DB_PORT", "3306")),
            database=os.getenv("DB_NAME", "IdatenOps"),
            query={"charset": "utf8mb4"},
        )

    raise RuntimeError(
        "Set IDATENOPS_DATABASE_URL to the MySQL 8 connection URL "
        "before using database features."
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create one process-wide SQLAlchemy Engine on first database use."""

    settings = get_settings()
    return create_engine(
        _database_url(),
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_timeout=settings.database_pool_timeout_seconds,
        connect_args={
            "connect_timeout": settings.database_connect_timeout_seconds,
            "read_timeout": settings.database_read_timeout_seconds,
            "write_timeout": settings.database_write_timeout_seconds,
        },
        future=True,
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Return a reusable factory; each request still receives a new Session."""

    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )


def get_db_session() -> Generator[Session, None, None]:
    """Yield one request-scoped Session and always close it afterwards.

    This generator is designed for FastAPI's ``Depends`` system. It does not
    commit automatically. Services own transaction boundaries explicitly.
    """

    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def check_database_connection() -> dict[str, str]:
    """Check that MySQL is reachable and return database name and version."""
    with get_engine().connect() as connection:
        database_name = connection.execute(text("SELECT DATABASE()")).scalar_one()
        database_version = connection.execute(text("SELECT VERSION()")).scalar_one()
    return {
        "database": str(database_name),
        "version": str(database_version),
    }


def dispose_database() -> None:
    """Close pooled connections and clear cached factories during shutdown."""

    if get_engine.cache_info().currsize:
        get_engine().dispose()

    get_session_factory.cache_clear()
    get_engine.cache_clear()
