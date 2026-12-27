from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, inspect, text

PARENT_REVISION = "c8d9e0f1a2b3"
GEOMETRY_REVISION = "d9e0f1a2b3c4"


@pytest.fixture
def migration_connection(test_database_url: str) -> Iterator[Connection]:
    engine = create_engine(
        test_database_url.replace("postgresql+asyncpg://", "postgresql+psycopg://")
    )
    with engine.connect() as connection:
        yield connection
    engine.dispose()


def _config(connection: Connection) -> Config:
    root = Path(__file__).resolve().parents[2]
    config = Config(root / "alembic.ini")
    config.attributes["connection"] = connection
    return config


def test_geometry_resolution_migration_upgrade_and_downgrade(
    migration_connection: Connection,
) -> None:
    config = _config(migration_connection)
    command.upgrade(config, PARENT_REVISION)
    assert "evidence_class" not in {
        column["name"]
        for column in inspect(migration_connection).get_columns("change_atlas_geometry_versions")
    }

    command.upgrade(config, GEOMETRY_REVISION)
    inspector = inspect(migration_connection)
    columns = {column["name"] for column in inspector.get_columns("change_atlas_geometry_versions")}
    assert {
        "evidence_class",
        "source_map_reference",
        "control_point_count",
        "positional_accuracy_m",
        "validation_results",
        "supersedes_geometry_id",
    } <= columns
    assert "change_atlas_geometry_review_decisions" in inspector.get_table_names()
    assert inspector.get_foreign_keys("change_atlas_geometry_review_decisions")

    checks = {
        row["name"]: row["sqltext"]
        for row in inspector.get_check_constraints("change_atlas_geometry_versions")
    }
    assert "ck_ca_geometry_evidence_class_method" in checks
    assert "ck_ca_geometry_derived_requires_review" in checks
    assert "ck_ca_geometry_singapore_bounds" in checks
    assert "ck_ca_geometry_derivation_evidence" in checks

    immutable = migration_connection.scalar(
        text(
            "SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE NOT tgisinternal "
            "AND tgname='change_atlas_geometry_review_decisions_immutable')"
        )
    )
    assert immutable is True
    supersession_guard = migration_connection.scalar(
        text(
            "SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE NOT tgisinternal "
            "AND tgname='change_atlas_geometry_supersession_valid')"
        )
    )
    assert supersession_guard is True

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(migration_connection)
    assert "change_atlas_geometry_review_decisions" not in inspector.get_table_names()
    assert "evidence_class" not in {
        column["name"] for column in inspector.get_columns("change_atlas_geometry_versions")
    }
