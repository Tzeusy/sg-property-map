"""add challenge_count to runs

Revision ID: c4d29f9b81d2
Revises: a1b2c3d4e5f6
Create Date: 2026-03-07 00:00:00.000000+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4d29f9b81d2"
down_revision: str | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Persist per-run anti-bot challenge telemetry for run-history reporting.
    op.add_column(
        "runs",
        sa.Column(
            "challenge_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.alter_column("runs", "challenge_count", server_default=None)


def downgrade() -> None:
    op.drop_column("runs", "challenge_count")
