"""add heatmap accessibility precompute tables

Revision ID: 5d96d8c7a1b4
Revises: 9b4d42f06a81
Create Date: 2026-03-17

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5d96d8c7a1b4"
down_revision: str | None = "9b4d42f06a81"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "heatmap_accessibility_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("inputs_fingerprint", sa.String(), nullable=False),
        sa.Column("train_weight", sa.Float(), nullable=False),
        sa.Column("bus_weight", sa.Float(), nullable=False),
        sa.Column("facilities_weight", sa.Float(), nullable=False),
        sa.Column("train_radius_m", sa.Float(), nullable=False),
        sa.Column("bus_radius_m", sa.Float(), nullable=False),
        sa.Column("facilities_radius_m", sa.Float(), nullable=False),
        sa.Column("score_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "inputs_fingerprint",
            name="uq_heatmap_accessibility_runs_inputs_fingerprint",
        ),
    )

    op.create_table(
        "heatmap_accessibility_scores",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("property_id", sa.Integer(), nullable=False),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("train_proximity", sa.Float(), nullable=False),
        sa.Column("bus_proximity", sa.Float(), nullable=False),
        sa.Column("facilities_proximity", sa.Float(), nullable=False),
        sa.Column("accessibility_score", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["property_id"],
            ["properties.id"],
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["heatmap_accessibility_runs.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "run_id",
            "property_id",
            name="uq_heatmap_accessibility_scores_run_property",
        ),
    )

    op.create_index(
        "ix_heatmap_accessibility_scores_run_id",
        "heatmap_accessibility_scores",
        ["run_id"],
        unique=False,
    )
    op.create_index(
        "ix_heatmap_accessibility_scores_property_id",
        "heatmap_accessibility_scores",
        ["property_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_heatmap_accessibility_scores_property_id",
        table_name="heatmap_accessibility_scores",
    )
    op.drop_index(
        "ix_heatmap_accessibility_scores_run_id",
        table_name="heatmap_accessibility_scores",
    )
    op.drop_table("heatmap_accessibility_scores")
    op.drop_table("heatmap_accessibility_runs")
