from __future__ import annotations

import os
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from main.config.logging import get_logger

logger = get_logger(__name__, component="database")


def get_database_url() -> str:
    """Get the database URL from environment or use the default PostgreSQL URL."""
    return os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent",
    )


def create_engine(database_url: str | None = None):
    """Create an async SQLAlchemy engine.

    When OpenTelemetry is enabled the underlying synchronous engine is
    automatically instrumented to produce DB spans (query type, table name,
    duration).
    """
    url = database_url or get_database_url()

    engine = create_async_engine(url, echo=False)

    # Instrument the engine for OpenTelemetry tracing + pool metrics.
    try:
        from main.telemetry.db import instrument_engine

        instrument_engine(engine.sync_engine)
    except Exception:
        logger.debug("sqlalchemy_otel_instrumentation_skipped", exc_info=True)

    return engine


# Module-level engine and session factory (lazily initialized)
_engine = None
_session_factory = None


def _get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _engine, _session_factory
    if _session_factory is None:
        _engine = create_engine()
        _session_factory = async_sessionmaker(
            bind=_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Async context manager that yields a database session.

    Usage:
        async for session in get_session():
            result = await session.execute(...)
    """
    factory = _get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
