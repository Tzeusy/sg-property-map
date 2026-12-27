"""Alembic environment configuration for async SQLAlchemy migrations.

This module is invoked by Alembic when running migrations. It supports:

1. **CLI mode** — ``uv run alembic upgrade head`` creates its own async
   engine from ``DATABASE_URL`` and calls ``asyncio.run()``.
2. **Programmatic mode** — ``init_db()`` passes an already-open
   synchronous ``Connection`` via ``config.attributes["connection"]``
   so that Alembic reuses the existing connection without a nested
   ``asyncio.run()``.
3. **Offline mode** — SQL script generation without a live database.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, pool
from sqlalchemy.ext.asyncio import async_engine_from_config

# Import all models so they register with Base.metadata *before* autogenerate
# compares the metadata to the database.
import main.models as _models
from main.db.session import get_database_url
from main.models.base import Base

_ = _models

# Alembic Config object -- provides access to values within alembic.ini.
config = context.config

# Set up Python logging from the alembic.ini [loggers] section.
# In programmatic mode (init_db passes a connection), the application has
# already configured logging via structlog.  Calling fileConfig with the
# default disable_existing_loggers=True would destroy the structlog handler
# and disable uvicorn/FastAPI loggers, silencing all subsequent output.
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# The MetaData object for 'autogenerate' support.
target_metadata = Base.metadata


def _get_url() -> str:
    """Resolve the database URL.

    Priority:
      1. ``sqlalchemy.url`` explicitly set in alembic.ini (or via -x sqlalchemy.url=...)
      2. ``DATABASE_URL`` environment variable (via :func:`main.db.session.get_database_url`)
    """
    url = config.get_main_option("sqlalchemy.url")
    if url:
        return url
    return get_database_url()


def _run_migrations(connection: Connection) -> None:
    """Configure the migration context and run all pending migrations."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    Generates SQL scripts without requiring a live database connection.
    """
    url = _get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


async def _run_async_migrations() -> None:
    """Create an async engine from config and run migrations."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _get_url()

    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    If a ``connection`` was injected via ``config.attributes`` (the
    programmatic path from ``init_db``), reuse it directly. Otherwise,
    create a fresh async engine from the resolved database URL (the CLI
    ``uv run alembic`` path).
    """
    connectable = config.attributes.get("connection")

    if connectable is not None:
        # Programmatic path: connection already provided by init_db.
        _run_migrations(connectable)
    else:
        # CLI path: create our own async engine.
        asyncio.run(_run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
