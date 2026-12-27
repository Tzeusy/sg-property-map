"""add geo_source_snapshots table for geodata baseline ingestion

Revision ID: c2b20f8b4a1d
Revises: 6ca1a4102988
Create Date: 2026-02-24 00:00:00.000000+00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c2b20f8b4a1d"
down_revision: str | None = "6ca1a4102988"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "geo_source_snapshots",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("dataset_key", sa.String(), nullable=False),
        sa.Column("source_name", sa.String(), nullable=False),
        sa.Column("adapter_name", sa.String(), nullable=False),
        sa.Column("extraction_method", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("schema_fingerprint", sa.String(), nullable=False),
        sa.Column("payload_fingerprint", sa.String(), nullable=False),
        sa.Column("schema_fields", sa.JSON(), nullable=False),
        sa.Column("required_fields", sa.JSON(), nullable=False),
        sa.Column("record_count", sa.Integer(), nullable=False),
        sa.Column("normalized_payload", sa.JSON(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("schema_changed", sa.Boolean(), nullable=False),
        sa.Column("previous_schema_fingerprint", sa.String(), nullable=True),
        sa.Column("failure_reason", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_geo_source_snapshots_dataset_source_status",
        "geo_source_snapshots",
        ["dataset_key", "source_name", "status"],
        unique=False,
    )
    op.create_index(
        "ix_geo_source_snapshots_published_at",
        "geo_source_snapshots",
        ["published_at"],
        unique=False,
    )
    op.create_index(
        "ix_geo_source_snapshots_dataset_source_payload",
        "geo_source_snapshots",
        ["dataset_key", "source_name", "payload_fingerprint"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_geo_source_snapshots_dataset_source_payload",
        table_name="geo_source_snapshots",
    )
    op.drop_index("ix_geo_source_snapshots_published_at", table_name="geo_source_snapshots")
    op.drop_index(
        "ix_geo_source_snapshots_dataset_source_status",
        table_name="geo_source_snapshots",
    )
    op.drop_table("geo_source_snapshots")
