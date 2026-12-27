"""add lease_commence_year and lease_total_years to transactions

Revision ID: d1e2f3a4b5c6
Revises: c5d7e9f1a3b5
Create Date: 2026-03-18 12:00:00.000000+00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d1e2f3a4b5c6"
down_revision: str | None = "c5d7e9f1a3b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "transactions",
        sa.Column("lease_commence_year", sa.SmallInteger(), nullable=True),
    )
    op.add_column("transactions", sa.Column("lease_total_years", sa.SmallInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("transactions", "lease_total_years")
    op.drop_column("transactions", "lease_commence_year")
