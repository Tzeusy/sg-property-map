"""Shared pytest fixtures for the property-agent test suite."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from main.config.settings import Settings
from main.db.init import init_db

_TEST_DB_USER = "property_agent"
_TEST_DB_PASSWORD = "property_agent"
_TEST_DB_HOST = "localhost"
_TEST_DB_PORT = 54321


def _admin_database_url() -> str:
    return (
        f"postgresql://{_TEST_DB_USER}:{_TEST_DB_PASSWORD}"
        f"@{_TEST_DB_HOST}:{_TEST_DB_PORT}/postgres"
    )


def _async_database_url(db_name: str) -> str:
    return (
        f"postgresql+asyncpg://{_TEST_DB_USER}:{_TEST_DB_PASSWORD}"
        f"@{_TEST_DB_HOST}:{_TEST_DB_PORT}/{db_name}"
    )


@pytest.fixture(autouse=True)
def _set_test_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure deterministic settings state for any code path that calls get_settings()."""
    # Disable telemetry during tests to avoid connecting to non-existent collectors.
    monkeypatch.setenv("ENABLE_TELEMETRY", "false")
    # Reset the module-level singleton so each test gets a fresh Settings
    import main.config.settings as _mod

    _mod._settings = None


@pytest.fixture
def project_root() -> Path:
    """Return the project root directory."""
    return Path(__file__).resolve().parents[2]


@pytest.fixture
def settings(project_root: Path) -> Settings:
    """Return a Settings instance configured for testing.

    Uses a PostgreSQL-style URL and the real config/ YAML files. Telemetry is
    disabled to avoid OTLP exporter connections in tests.
    """
    return Settings(
        database_url=(
            "postgresql+asyncpg://property_agent:property_agent@localhost:54321/"
            "test_property_agent"
        ),
        config_dir=project_root / "config",
        enable_telemetry=False,
    )


@pytest.fixture
def test_database_url() -> Iterator[str]:
    """Create and destroy a unique PostgreSQL database for a test invocation."""
    db_name = f"test_property_agent_{uuid4().hex[:8]}"

    with psycopg.connect(_admin_database_url(), autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(
            sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name))
        )

    try:
        yield _async_database_url(db_name)
    finally:
        with psycopg.connect(_admin_database_url(), autocommit=True) as conn, conn.cursor() as cur:
            cur.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
                    sql.Identifier(db_name)
                )
            )


@pytest.fixture
async def db_engine(test_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Create an async SQLAlchemy engine backed by a temporary PostgreSQL DB.

    Schema is initialized via Alembic migrations.
    """
    engine = create_async_engine(test_database_url, echo=False)
    await init_db(engine)
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(db_engine) -> AsyncIterator[AsyncSession]:
    """Yield an async database session that rolls back after each test."""
    factory = async_sessionmaker(
        bind=db_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with factory() as session:
        yield session
        await session.rollback()
