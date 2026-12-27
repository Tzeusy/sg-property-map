"""add accessibility_weight_profiles JSON column to users

Revision ID: b3e4f5a6c7d8
Revises: a3b5c7d9e1f2
Create Date: 2026-03-18

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b3e4f5a6c7d8"
down_revision: str | None = "a3b5c7d9e1f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("accessibility_weight_profiles", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "accessibility_weight_profiles")
