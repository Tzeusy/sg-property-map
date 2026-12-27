"""add family_signals JSON column to heatmap_accessibility_scores

Revision ID: a3b5c7d9e1f2
Revises: 7d31f4ab9e22
Create Date: 2026-03-18

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a3b5c7d9e1f2"
down_revision: str | None = "7d31f4ab9e22"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Add family_signals JSON column to store per-family proximity signals.
    # Nullable during transition — existing rows will have NULL until next
    # precomputation run backfills them.
    op.add_column(
        "heatmap_accessibility_scores",
        sa.Column("family_signals", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("heatmap_accessibility_scores", "family_signals")
