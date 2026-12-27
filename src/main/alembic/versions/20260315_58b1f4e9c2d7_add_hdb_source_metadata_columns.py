"""add hdb source metadata columns

Revision ID: 58b1f4e9c2d7
Revises: f17d3c6ab921
Create Date: 2026-03-15

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "58b1f4e9c2d7"
down_revision: str | None = "f17d3c6ab921"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sources", sa.Column("source_identifier", sa.String(), nullable=True))
    op.add_column("sources", sa.Column("dataset_id", sa.String(), nullable=True))
    op.add_column("sources", sa.Column("dataset_family", sa.String(), nullable=True))
    op.add_column("sources", sa.Column("extraction_method", sa.String(), nullable=True))
    op.add_column("sources", sa.Column("refresh_cadence", sa.String(), nullable=True))
    op.add_column("sources", sa.Column("license_name", sa.String(), nullable=True))
    op.add_column("sources", sa.Column("license_url", sa.String(), nullable=True))

    op.create_index(
        "ix_sources_source_identifier",
        "sources",
        ["source_identifier"],
        unique=True,
    )
    op.create_index("ix_sources_dataset_id", "sources", ["dataset_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_sources_dataset_id", table_name="sources")
    op.drop_index("ix_sources_source_identifier", table_name="sources")

    op.drop_column("sources", "license_url")
    op.drop_column("sources", "license_name")
    op.drop_column("sources", "refresh_cadence")
    op.drop_column("sources", "extraction_method")
    op.drop_column("sources", "dataset_family")
    op.drop_column("sources", "dataset_id")
    op.drop_column("sources", "source_identifier")
