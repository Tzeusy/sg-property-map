"""Smoke tests verifying core PostgreSQL infrastructure works end-to-end."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def test_db_session_works(db_session: AsyncSession) -> None:
    """Verify the test database session can execute a basic query."""
    result = await db_session.execute(text("SELECT 1"))
    assert result.scalar() == 1


async def test_db_tables_created(db_session: AsyncSession) -> None:
    """Verify init_db created the expected core tables."""
    result = await db_session.execute(
        text(
            "SELECT tablename FROM pg_catalog.pg_tables "
            "WHERE schemaname = 'public' ORDER BY tablename"
        )
    )
    tables = {row[0] for row in result.fetchall()}
    expected = {"listings", "sources", "runs", "listing_history", "tags"}
    assert expected.issubset(tables), f"Missing tables: {expected - tables}"
