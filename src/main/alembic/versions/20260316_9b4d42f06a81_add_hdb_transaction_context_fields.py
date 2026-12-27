"""add hdb transaction context fields

Revision ID: 9b4d42f06a81
Revises: 58b1f4e9c2d7
Create Date: 2026-03-16

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9b4d42f06a81"
down_revision: str | None = "58b1f4e9c2d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("transactions", sa.Column("source_identifier", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("source_dataset_id", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("housing_segment", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("lat", sa.Float(), nullable=True))
    op.add_column("transactions", sa.Column("lon", sa.Float(), nullable=True))
    op.add_column(
        "transactions",
        sa.Column("location_resolution_status", sa.String(), nullable=True),
    )
    op.add_column("transactions", sa.Column("hdb_town", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("hdb_flat_type", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("hdb_block", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("hdb_street_name", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("hdb_storey_range", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("hdb_lease_commence_date", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("hdb_remaining_lease", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("hdb_flat_model", sa.String(), nullable=True))

    op.create_index(
        "ix_transactions_source_identifier",
        "transactions",
        ["source_identifier"],
        unique=False,
    )
    op.create_index(
        "ix_transactions_source_dataset_id",
        "transactions",
        ["source_dataset_id"],
        unique=False,
    )
    op.create_index(
        "ix_transactions_housing_segment",
        "transactions",
        ["housing_segment"],
        unique=False,
    )
    op.create_index(
        "ix_transactions_hdb_town",
        "transactions",
        ["hdb_town"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_transactions_hdb_town", table_name="transactions")
    op.drop_index("ix_transactions_housing_segment", table_name="transactions")
    op.drop_index("ix_transactions_source_dataset_id", table_name="transactions")
    op.drop_index("ix_transactions_source_identifier", table_name="transactions")

    op.drop_column("transactions", "hdb_flat_model")
    op.drop_column("transactions", "hdb_remaining_lease")
    op.drop_column("transactions", "hdb_lease_commence_date")
    op.drop_column("transactions", "hdb_storey_range")
    op.drop_column("transactions", "hdb_street_name")
    op.drop_column("transactions", "hdb_block")
    op.drop_column("transactions", "hdb_flat_type")
    op.drop_column("transactions", "hdb_town")
    op.drop_column("transactions", "location_resolution_status")
    op.drop_column("transactions", "lon")
    op.drop_column("transactions", "lat")
    op.drop_column("transactions", "housing_segment")
    op.drop_column("transactions", "source_dataset_id")
    op.drop_column("transactions", "source_identifier")
