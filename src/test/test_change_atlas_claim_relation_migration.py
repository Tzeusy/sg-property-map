from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, MetaData, create_engine, inspect, text

from main.models import Base

PARENT_REVISION = "b7c8d9e0f1a2"
RELATION_REVISION = "c8d9e0f1a2b3"
RELATION_TABLES = {
    "change_atlas_claim_relation_proposals",
    "change_atlas_claim_relation_review_decisions",
}


@pytest.fixture
def migration_connection(test_database_url: str) -> Iterator[Connection]:
    sync_url = test_database_url.replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = create_engine(sync_url)
    with engine.connect() as connection:
        yield connection
    engine.dispose()


def _config(connection: Connection) -> Config:
    root = Path(__file__).resolve().parents[2]
    config = Config(root / "alembic.ini")
    config.attributes["connection"] = connection
    return config


def test_claim_relation_migration_round_trip_triggers_and_model_parity(
    migration_connection: Connection,
) -> None:
    config = _config(migration_connection)
    command.upgrade(config, PARENT_REVISION)
    assert not (RELATION_TABLES & set(inspect(migration_connection).get_table_names()))

    command.upgrade(config, RELATION_REVISION)
    inspector = inspect(migration_connection)
    assert set(inspector.get_table_names()) >= RELATION_TABLES
    trigger_names = {
        row.trigger_name
        for row in migration_connection.execute(
            text(
                "SELECT tgname AS trigger_name FROM pg_trigger "
                "WHERE NOT tgisinternal AND tgname LIKE "
                "'change_atlas_claim_relation_%'"
            )
        )
    }
    assert {
        "change_atlas_claim_relation_proposals_immutable",
        "change_atlas_claim_relation_proposals_validate_lineage",
        "change_atlas_claim_relation_reviews_apply",
        "change_atlas_claim_relation_reviews_immutable",
        "change_atlas_claim_relation_reviews_validate",
    } <= trigger_names

    def include_relation_object(
        object_: object,
        name: str | None,
        type_: str,
        reflected: bool,
        compare_to: object | None,
    ) -> bool:
        del reflected, compare_to
        table = getattr(object_, "table", None)
        table_name = getattr(table, "name", None)
        if type_ == "table":
            table_name = name
        return isinstance(table_name, str) and table_name in RELATION_TABLES

    context = MigrationContext.configure(
        migration_connection,
        opts={"include_object": include_relation_object},
    )
    metadata = MetaData()
    for table_name in (
        "change_atlas_source_releases",
        "change_atlas_normalized_documents",
        "change_atlas_evidence_blocks",
        "change_atlas_extraction_work",
        "change_atlas_extraction_budget_reservations",
        "change_atlas_extraction_attempts",
        "change_atlas_proposed_claims",
        "change_atlas_proposed_claim_evidence",
        "change_atlas_claim_relation_proposals",
        "change_atlas_claim_relation_review_decisions",
    ):
        Base.metadata.tables[table_name].to_metadata(metadata)
    assert compare_metadata(context, metadata) == []

    command.downgrade(config, PARENT_REVISION)
    assert not (RELATION_TABLES & set(inspect(migration_connection).get_table_names()))
    command.upgrade(config, RELATION_REVISION)
    assert set(inspect(migration_connection).get_table_names()) >= RELATION_TABLES
