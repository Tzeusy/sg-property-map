from __future__ import annotations

# Behavior evidence: REQ-data-model-046.
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, MetaData, create_engine, inspect, text

from main.models import Base

ATLAS_REVISION = "6a7b8c9d0e1f"
PARENT_REVISION = "a9c8d7e6f5b4"
ATLAS_TABLES = {
    "change_atlas_source_releases",
    "change_atlas_fetch_observations",
    "change_atlas_events",
    "change_atlas_event_versions",
    "change_atlas_event_version_sources",
    "change_atlas_milestones",
    "change_atlas_event_relationships",
    "change_atlas_geometry_versions",
    "change_atlas_planning_parcel_versions",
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


def test_atlas_migration_upgrade_downgrade_and_upgrade_again(
    migration_connection: Connection,
) -> None:
    config = _config(migration_connection)
    command.upgrade(config, PARENT_REVISION)
    assert not (ATLAS_TABLES & set(inspect(migration_connection).get_table_names()))

    command.upgrade(config, ATLAS_REVISION)
    inspector = inspect(migration_connection)
    assert set(inspector.get_table_names()) >= ATLAS_TABLES

    for table in ATLAS_TABLES:
        assert inspector.get_pk_constraint(table)["constrained_columns"]
    assert inspector.get_foreign_keys("change_atlas_event_version_sources")
    assert inspector.get_foreign_keys("change_atlas_geometry_versions")
    assert inspector.get_foreign_keys("change_atlas_planning_parcel_versions")
    assert inspector.get_check_constraints("change_atlas_event_versions")
    assert inspector.get_check_constraints("change_atlas_geometry_versions")

    indexes = {
        index["name"]: index for table in ATLAS_TABLES for index in inspector.get_indexes(table)
    }
    required_indexes = {
        "ix_change_atlas_event_versions_knowledge_gist",
        "ix_change_atlas_event_versions_effective_gist",
        "ix_change_atlas_event_versions_public_gist",
        "ix_change_atlas_event_versions_asof",
        "ix_change_atlas_geometry_versions_geometry_gist",
        "ix_change_atlas_geometry_versions_effective_gist",
        "ix_change_atlas_geometry_versions_knowledge_gist",
        "ix_change_atlas_geometry_versions_asof",
        "ix_change_atlas_geometry_versions_observation",
        "ix_change_atlas_planning_parcel_geometry_gist",
        "ix_change_atlas_planning_parcel_effective_gist",
        "ix_change_atlas_planning_parcel_knowledge_gist",
        "ix_change_atlas_planning_parcel_public_gist",
        "ix_change_atlas_planning_parcel_asof",
        "ix_change_atlas_planning_parcel_observation",
        "ix_change_atlas_event_version_sources_observation",
    }
    assert required_indexes <= indexes.keys()
    assert all(
        indexes[name]["dialect_options"]["postgresql_using"] == "gist"
        for name in required_indexes
        if name.endswith("gist")
    )

    exclusion_names = {
        row.constraint_name
        for row in migration_connection.execute(
            text(
                "SELECT conname AS constraint_name FROM pg_constraint "
                "WHERE contype = 'x' AND conrelid = "
                "'change_atlas_event_versions'::regclass"
            )
        )
    }
    assert "ex_change_atlas_event_versions_canonical_knowledge" in exclusion_names
    geometry_exclusion_names = {
        row.constraint_name
        for row in migration_connection.execute(
            text(
                "SELECT conname AS constraint_name FROM pg_constraint "
                "WHERE contype = 'x' AND conrelid = "
                "'change_atlas_geometry_versions'::regclass"
            )
        )
    }
    assert "ex_change_atlas_geometry_versions_canonical_role_knowledge" in geometry_exclusion_names
    trigger_names = {
        row.trigger_name
        for row in migration_connection.execute(
            text(
                "SELECT tgname AS trigger_name FROM pg_trigger "
                "WHERE NOT tgisinternal AND tgname LIKE 'change_atlas_%lineage_required'"
            )
        )
    }
    assert trigger_names == {
        "change_atlas_event_version_lineage_required",
        "change_atlas_source_link_lineage_required",
    }
    spatial_trigger_names = {
        row.trigger_name
        for row in migration_connection.execute(
            text(
                "SELECT tgname AS trigger_name FROM pg_trigger "
                "WHERE NOT tgisinternal AND tgname LIKE 'change_atlas_%_spatial_chronology'"
            )
        )
    }
    assert spatial_trigger_names == {
        "change_atlas_geometry_spatial_chronology",
        "change_atlas_observation_spatial_chronology",
        "change_atlas_parent_spatial_chronology",
        "change_atlas_parcel_spatial_chronology",
        "change_atlas_source_link_spatial_chronology",
    }
    immutable_trigger_names = {
        row.trigger_name
        for row in migration_connection.execute(
            text(
                "SELECT tgname AS trigger_name FROM pg_trigger "
                "WHERE NOT tgisinternal AND tgname LIKE 'change_atlas_%_immutable'"
            )
        )
    }
    assert immutable_trigger_names == {
        "change_atlas_event_version_identity_immutable",
        "change_atlas_event_version_z_canonical_immutable",
        "change_atlas_fetch_observation_immutable",
        "change_atlas_geometry_canonical_immutable",
        "change_atlas_geometry_parent_accepted_immutable",
        "change_atlas_milestone_canonical_immutable",
        "change_atlas_relationship_canonical_immutable",
        "change_atlas_source_release_immutable",
        "change_atlas_source_link_canonical_immutable",
        "change_atlas_source_link_accepted_immutable",
    }
    child_guard_definitions = {
        row.trigger_name: row.trigger_definition
        for row in migration_connection.execute(
            text(
                "SELECT tgname AS trigger_name, pg_get_triggerdef(oid) AS trigger_definition "
                "FROM pg_trigger WHERE NOT tgisinternal AND tgname IN "
                "('change_atlas_milestone_canonical_immutable', "
                "'change_atlas_relationship_canonical_immutable')"
            )
        )
    }
    assert set(child_guard_definitions) == {
        "change_atlas_milestone_canonical_immutable",
        "change_atlas_relationship_canonical_immutable",
    }
    assert all(
        "BEFORE INSERT OR DELETE OR UPDATE" in definition
        for definition in child_guard_definitions.values()
    )
    supersedes_fk = migration_connection.execute(
        text(
            "SELECT condeferrable, condeferred FROM pg_constraint "
            "WHERE conname='fk_change_atlas_event_versions_supersedes_same_event'"
        )
    ).one()
    assert supersedes_fk == (False, False)

    command.downgrade(config, PARENT_REVISION)
    assert not (ATLAS_TABLES & set(inspect(migration_connection).get_table_names()))
    installed_extensions = {
        row.extname
        for row in migration_connection.execute(text("SELECT extname FROM pg_extension"))
    }
    assert {"postgis", "btree_gist"} <= installed_extensions
    assert (
        migration_connection.scalar(
            text("SELECT to_regprocedure('change_atlas_enforce_canonical_lineage()')")
        )
        is None
    )
    assert (
        migration_connection.scalar(
            text("SELECT to_regprocedure('change_atlas_enforce_spatial_chronology()')")
        )
        is None
    )
    assert (
        migration_connection.scalar(
            text("SELECT to_regprocedure('change_atlas_lock_event_versions(bigint[])')")
        )
        is None
    )
    assert (
        migration_connection.scalar(
            text("SELECT to_regprocedure('change_atlas_reject_evidence_mutation()')")
        )
        is None
    )
    assert (
        migration_connection.scalar(
            text("SELECT to_regprocedure('change_atlas_reject_event_version_identity_mutation()')")
        )
        is None
    )
    assert (
        migration_connection.scalar(
            text("SELECT to_regprocedure('change_atlas_guard_canonical_mutation()')")
        )
        is None
    )
    assert (
        migration_connection.scalar(
            text("SELECT to_regprocedure('change_atlas_reject_accepted_source_link_mutation()')")
        )
        is None
    )
    assert (
        migration_connection.scalar(
            text("SELECT to_regprocedure('change_atlas_reject_accepted_geometry_insert()')")
        )
        is None
    )

    command.upgrade(config, ATLAS_REVISION)
    assert set(inspect(migration_connection).get_table_names()) >= ATLAS_TABLES

    def include_atlas_object(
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
        return isinstance(table_name, str) and table_name in ATLAS_TABLES

    context = MigrationContext.configure(
        migration_connection,
        opts={"include_object": include_atlas_object},
    )
    atlas_metadata = MetaData()
    for table in Base.metadata.tables.values():
        if table.name in ATLAS_TABLES:
            table.to_metadata(atlas_metadata)
    differences = compare_metadata(context, atlas_metadata)
    later_geometry_columns = {
        "evidence_class",
        "source_map_reference",
        "control_point_count",
        "positional_accuracy_m",
        "validation_results",
        "supersedes_geometry_id",
    }
    assert {
        difference[3].name for difference in differences if difference[0] == "add_column"
    } == later_geometry_columns
    assert {difference[1].name for difference in differences if difference[0] == "add_index"} == {
        "ix_change_atlas_geometry_versions_supersedes"
    }
    assert sum(difference[0] == "add_fk" for difference in differences) == 1
    assert len(differences) == len(later_geometry_columns) + 2
