"""add lease_commence_year and lease_total_years to properties

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-03-18 14:00:00.000000+00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e2f3a4b5c6d7"
down_revision: str | None = "d1e2f3a4b5c6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("properties", sa.Column("lease_commence_year", sa.SmallInteger(), nullable=True))
    op.add_column("properties", sa.Column("lease_total_years", sa.SmallInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("properties", "lease_total_years")
    op.drop_column("properties", "lease_commence_year")
