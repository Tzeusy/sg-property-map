"""add geodata status operations table

Revision ID: e8c4b6b7d9f1
Revises: 6ca1a4102988
Create Date: 2026-02-24 01:42:00.000000+00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e8c4b6b7d9f1"
down_revision: str | None = "6ca1a4102988"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "geodata_statuses",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("family", sa.String(), nullable=False),
        sa.Column("cadence_bucket", sa.String(), nullable=False),
        sa.Column("source_name", sa.String(), nullable=False),
        sa.Column("dataset_ids", sa.JSON(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=True),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("freshness_state", sa.String(), nullable=False),
        sa.Column("schema_fingerprint", sa.String(), nullable=True),
        sa.Column("active_alerts", sa.JSON(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("family"),
    )
    op.create_index("ix_geodata_statuses_family", "geodata_statuses", ["family"], unique=True)
    op.create_index(
        "ix_geodata_statuses_cadence_bucket", "geodata_statuses", ["cadence_bucket"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_geodata_statuses_cadence_bucket", table_name="geodata_statuses")
    op.drop_index("ix_geodata_statuses_family", table_name="geodata_statuses")
    op.drop_table("geodata_statuses")
