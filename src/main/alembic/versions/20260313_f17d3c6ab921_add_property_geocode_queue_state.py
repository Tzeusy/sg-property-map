"""add property geocode queue state

Revision ID: f17d3c6ab921
Revises: 2e3b82dcbd4d
Create Date: 2026-03-13 00:00:00.000000+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f17d3c6ab921"
down_revision: str | None = "2e3b82dcbd4d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "properties",
        sa.Column(
            "geocode_status",
            sa.String(),
            nullable=False,
            server_default="pending",
        ),
    )
    op.add_column(
        "properties",
        sa.Column(
            "geocode_onemap_failures",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "properties",
        sa.Column(
            "geocode_nominatim_failures",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "properties",
        sa.Column("geocode_last_attempted_at", sa.DateTime(), nullable=True),
    )
    op.add_column(
        "properties",
        sa.Column("geocode_next_attempt_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_properties_geocode_queue",
        "properties",
        ["geocode_status", "geocode_next_attempt_at", "id"],
    )

    op.execute(
        sa.text(
            """
            UPDATE properties
            SET geocode_status = CASE
                WHEN lat IS NOT NULL AND lon IS NOT NULL THEN 'resolved'
                ELSE 'pending'
            END,
            geocode_onemap_failures = 0,
            geocode_nominatim_failures = 0,
            geocode_last_attempted_at = NULL,
            geocode_next_attempt_at = NULL
            """
        )
    )

    op.alter_column("properties", "geocode_status", server_default=None)
    op.alter_column("properties", "geocode_onemap_failures", server_default=None)
    op.alter_column("properties", "geocode_nominatim_failures", server_default=None)


def downgrade() -> None:
    op.drop_index("ix_properties_geocode_queue", table_name="properties")
    op.drop_column("properties", "geocode_next_attempt_at")
    op.drop_column("properties", "geocode_last_attempted_at")
    op.drop_column("properties", "geocode_nominatim_failures")
    op.drop_column("properties", "geocode_onemap_failures")
    op.drop_column("properties", "geocode_status")
