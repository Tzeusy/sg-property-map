from __future__ import annotations

import hashlib
import importlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, MetaData, create_engine, inspect, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.schema import SchemaItem

from main.models import Base

PARENT_REVISION = "6a7b8c9d0e1f"
EXTRACTION_REVISION = "b7c8d9e0f1a2"
EXTRACTION_TABLES = {
    "change_atlas_normalized_documents",
    "change_atlas_evidence_blocks",
    "change_atlas_extraction_work",
    "change_atlas_extraction_reuse",
    "change_atlas_extraction_budget_reservations",
    "change_atlas_extraction_attempts",
    "change_atlas_proposed_claims",
    "change_atlas_proposed_claim_evidence",
    "change_atlas_review_decisions",
}


class _RecordingMigrationOperations:
    def __init__(self) -> None:
        self.created_tables: set[str] = set()

    def create_table(self, table_name: str, *schema_items: SchemaItem) -> None:
        assert all(isinstance(item, SchemaItem) for item in schema_items)
        self.created_tables.add(table_name)

    def create_index(self, *args: object, **kwargs: object) -> None:
        del args, kwargs

    def execute(self, *args: object, **kwargs: object) -> None:
        del args, kwargs


def test_extraction_migration_schema_declarations_construct(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migration = importlib.import_module(
        "main.alembic.versions.20260712_b7c8d9e0f1a2_add_change_atlas_extraction_lineage"
    )
    operations = _RecordingMigrationOperations()
    monkeypatch.setattr(migration, "op", operations)

    migration.upgrade()

    assert operations.created_tables == EXTRACTION_TABLES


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


def test_extraction_migration_round_trip_and_immutable_lineage(
    migration_connection: Connection,
) -> None:
    config = _config(migration_connection)
    command.upgrade(config, PARENT_REVISION)
    assert not (EXTRACTION_TABLES & set(inspect(migration_connection).get_table_names()))

    command.upgrade(config, EXTRACTION_REVISION)
    inspector = inspect(migration_connection)
    assert set(inspector.get_table_names()) >= EXTRACTION_TABLES
    assert inspector.get_unique_constraints("change_atlas_extraction_work")
    assert inspector.get_foreign_keys("change_atlas_proposed_claim_evidence")
    trigger_names = {
        row.trigger_name
        for row in migration_connection.execute(
            text(
                "SELECT tgname AS trigger_name FROM pg_trigger "
                "WHERE NOT tgisinternal AND tgname LIKE 'change_atlas_%'"
            )
        )
    }
    assert {
        "change_atlas_extraction_attempts_immutable",
        "change_atlas_proposed_claim_evidence_exact",
        "change_atlas_review_decisions_immutable",
        "change_atlas_review_decisions_validate",
        "change_atlas_review_decisions_apply",
        "change_atlas_proposed_claims_preserve_proposal",
    } <= trigger_names

    command.downgrade(config, PARENT_REVISION)
    assert not (EXTRACTION_TABLES & set(inspect(migration_connection).get_table_names()))
    command.upgrade(config, EXTRACTION_REVISION)
    assert set(inspect(migration_connection).get_table_names()) >= EXTRACTION_TABLES

    def include_extraction_object(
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
        return isinstance(table_name, str) and table_name in EXTRACTION_TABLES

    context = MigrationContext.configure(
        migration_connection,
        opts={"include_object": include_extraction_object},
    )
    extraction_metadata = MetaData()
    Base.metadata.tables["change_atlas_source_releases"].to_metadata(extraction_metadata)
    for table in Base.metadata.tables.values():
        if table.name in EXTRACTION_TABLES:
            table.to_metadata(extraction_metadata)
    assert compare_metadata(context, extraction_metadata) == []


def test_postgres_enforces_exact_evidence_and_terminal_review_lineage(
    migration_connection: Connection,
) -> None:
    command.upgrade(_config(migration_connection), EXTRACTION_REVISION)
    release_id = migration_connection.scalar(
        text(
            "INSERT INTO change_atlas_source_releases "
            "(source_id, official_release_id, content_sha256, byte_length, media_type, "
            "artifact_reference, retention_mode, schema_revision, schema_fingerprint, "
            "adapter_version) VALUES "
            "('lta-cross-island-line','release-1',:sha,17,'application/pdf','evidence/release-1',"
            "'operator_restricted_exact_bytes','v1',:sha,'adapter-v1') RETURNING id"
        ),
        {"sha": "1" * 64},
    )
    document_id = migration_connection.scalar(
        text(
            "INSERT INTO change_atlas_normalized_documents "
            "(source_release_id, normalizer_version, normalized_sha256, status) "
            "VALUES (:release_id,'pdf-map-v1',:sha,'ready') RETURNING id"
        ),
        {"release_id": release_id, "sha": "2" * 64},
    )
    block_id = migration_connection.scalar(
        text(
            "INSERT INTO change_atlas_evidence_blocks "
            "(normalized_document_id, structural_id, structural_path, content_sha256, "
            "normalized_text, source_mapping, source_start, source_end) VALUES "
            "(:document_id,:structural_id,'page/1/p/1',:content_sha,'Opening in 2032.',"
            "CAST(:mapping AS jsonb),0,16) RETURNING id"
        ),
        {
            "document_id": document_id,
            "structural_id": "3" * 64,
            "content_sha": "4" * 64,
            "mapping": '{"kind":"page","page":1}',
        },
    )
    work_id = migration_connection.scalar(
        text(
            "INSERT INTO change_atlas_extraction_work "
            "(work_key, source_id, source_run_key, evidence_block_id, evidence_structural_id, "
            "document_revision_sha256, contract_identity, state) VALUES "
            "(:work_key,'lta-cross-island-line','source-run-1',:block_id,:structural_id,:revision,"
            "'{\"prompt\":\"v1\"}'::jsonb,'queued') RETURNING id"
        ),
        {
            "work_key": "5" * 64,
            "block_id": block_id,
            "structural_id": "3" * 64,
            "revision": "2" * 64,
        },
    )
    reservation_id = migration_connection.scalar(
        text(
            "INSERT INTO change_atlas_extraction_budget_reservations "
            "(work_id, invocation_kind, estimated_input_tokens, estimated_cost_sgd, "
            "actual_input_tokens, actual_cost_sgd, state) VALUES "
            "(:work_id,'extract',20,0.02,12,0.01,'reconciled') RETURNING id"
        ),
        {"work_id": work_id},
    )
    attempt_id = migration_connection.scalar(
        text(
            "INSERT INTO change_atlas_extraction_attempts "
            "(work_id, budget_reservation_id, attempt_number, invocation_kind, state, "
            "resolved_provider, "
            "resolved_model, raw_response, input_tokens, output_tokens, call_cost, "
            "currency, pricing_version, pricing_provenance) VALUES "
            "(:work_id,:reservation_id,1,'extract','provider_succeeded','fake','fake/model@v1',"
            "'{}'::jsonb,12,4,0.01,'SGD','fake-v1',"
            "'{\"schedule\":\"unknown\"}'::jsonb) RETURNING id"
        ),
        {"work_id": work_id, "reservation_id": reservation_id},
    )
    claim_id = "6" * 64
    migration_connection.execute(
        text(
            "INSERT INTO change_atlas_proposed_claims "
            "(claim_id, work_id, attempt_id, claim_type, proposed_value, semantic_fingerprint, "
            "review_state, validation_outcomes) VALUES "
            "(:claim_id,:work_id,:attempt_id,'expected_year','{\"value\":\"2032\"}'::jsonb,"
            ":semantic,'needs_review','{\"evidence\":\"valid\"}'::jsonb)"
        ),
        {
            "claim_id": claim_id,
            "work_id": work_id,
            "attempt_id": attempt_id,
            "semantic": "7" * 64,
        },
    )

    with (
        pytest.raises(DBAPIError, match="does not exactly match"),
        migration_connection.begin_nested(),
    ):
        migration_connection.execute(
            text(
                "INSERT INTO change_atlas_proposed_claim_evidence "
                "(claim_id, evidence_block_id, evidence_structural_id, start_offset, "
                "end_offset, exact_quote, quote_sha256, source_mapping) VALUES "
                "(:claim_id,:block_id,:structural_id,11,15,'2033',:quote_sha,"
                "CAST(:mapping AS jsonb))"
            ),
            {
                "claim_id": claim_id,
                "block_id": block_id,
                "structural_id": "3" * 64,
                "quote_sha": "8" * 64,
                "mapping": '{"kind":"page","page":1}',
            },
        )

    migration_connection.execute(
        text(
            "INSERT INTO change_atlas_proposed_claim_evidence "
            "(claim_id, evidence_block_id, evidence_structural_id, start_offset, "
            "end_offset, exact_quote, quote_sha256, source_mapping) VALUES "
            "(:claim_id,:block_id,:structural_id,11,15,'2032',:quote_sha,"
            "CAST(:mapping AS jsonb))"
        ),
        {
            "claim_id": claim_id,
            "block_id": block_id,
            "structural_id": "3" * 64,
            "quote_sha": hashlib.sha256(b"2032").hexdigest(),
            "mapping": '{"kind":"page","page":1}',
        },
    )
    with (
        pytest.raises(DBAPIError, match="quote hash does not match"),
        migration_connection.begin_nested(),
    ):
        migration_connection.execute(
            text(
                "INSERT INTO change_atlas_proposed_claim_evidence "
                "(claim_id, evidence_block_id, evidence_structural_id, start_offset, "
                "end_offset, exact_quote, quote_sha256, source_mapping) VALUES "
                "(:claim_id,:block_id,:structural_id,11,15,'2032',:quote_sha,"
                "CAST(:mapping AS jsonb))"
            ),
            {
                "claim_id": claim_id,
                "block_id": block_id,
                "structural_id": "3" * 64,
                "quote_sha": "8" * 64,
                "mapping": '{"kind":"page","page":1}',
            },
        )
    with (
        pytest.raises(DBAPIError, match="original value does not match"),
        migration_connection.begin_nested(),
    ):
        migration_connection.execute(
            text(
                "INSERT INTO change_atlas_review_decisions "
                "(claim_id, decision, reviewer_id, reviewer_role, original_value, "
                "decided_value, reason, decided_at) VALUES "
                "(:claim_id,'approved','reviewer-1','atlas_source_steward',"
                "'{\"value\":\"wrong\"}'::jsonb,'{\"value\":\"2032\"}'::jsonb,"
                "'Reviewed exact evidence',now())"
            ),
            {"claim_id": claim_id},
        )

    migration_connection.execute(
        text(
            "INSERT INTO change_atlas_review_decisions "
            "(claim_id, decision, reviewer_id, reviewer_role, original_value, decided_value, "
            "reason, decided_at) VALUES "
            "(:claim_id,'approved','reviewer-1','atlas_source_steward',"
            "'{\"value\":\"2032\"}'::jsonb,'{\"value\":\"2032\"}'::jsonb,"
            "'Reviewed exact evidence',now())"
        ),
        {"claim_id": claim_id},
    )
    assert migration_connection.scalar(
        text("SELECT review_state FROM change_atlas_proposed_claims WHERE claim_id=:claim_id"),
        {"claim_id": claim_id},
    ) == "approved"
    with (
        pytest.raises(DBAPIError, match="immutable"),
        migration_connection.begin_nested(),
    ):
        migration_connection.execute(
            text("UPDATE change_atlas_extraction_attempts SET input_tokens=13 WHERE id=:id"),
            {"id": attempt_id},
        )
