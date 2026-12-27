"""remove deprecated user priority/profile columns

Revision ID: a9c8d7e6f5b4
Revises: b2c3d4e5f6a7
Create Date: 2026-03-23 00:00:00.000000+00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a9c8d7e6f5b4"
down_revision: str | None = "b2c3d4e5f6a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("users", "accessibility_weight_profiles")
    op.drop_column("users", "housing_priorities")


def downgrade() -> None:
    op.add_column("users", sa.Column("housing_priorities", sa.JSON(), nullable=True))
    op.add_column(
        "users",
        sa.Column("accessibility_weight_profiles", sa.JSON(), nullable=True),
    )
