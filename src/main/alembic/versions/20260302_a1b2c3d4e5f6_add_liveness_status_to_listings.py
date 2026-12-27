"""add liveness_status and liveness_checked_at to listings

Revision ID: a1b2c3d4e5f6
Revises: 6f1cf1a6b6a4
Create Date: 2026-03-02 00:00:00.000000+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "6f1cf1a6b6a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Add liveness_status column (nullable String; NULL means "not yet swept",
    # treated as "active" for display purposes).
    op.add_column(
        "listings",
        sa.Column("liveness_status", sa.String(), nullable=True),
    )
    # Add liveness_checked_at column (nullable DateTime; set by liveness sweep
    # and delta detection when a listing's URL is confirmed live or gone).
    op.add_column(
        "listings",
        sa.Column("liveness_checked_at", sa.DateTime(), nullable=True),
    )
    # Index to efficiently find stale candidates (listings not recently checked
    # ordered by oldest last_seen_at first).
    op.create_index(
        "ix_listings_liveness_status",
        "listings",
        ["liveness_status"],
    )


def downgrade() -> None:
    op.drop_index("ix_listings_liveness_status", table_name="listings")
    op.drop_column("listings", "liveness_checked_at")
    op.drop_column("listings", "liveness_status")
