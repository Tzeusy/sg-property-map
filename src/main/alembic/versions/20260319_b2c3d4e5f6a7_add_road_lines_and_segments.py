"""add road_lines and road_line_segments tables

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f7
Create Date: 2026-03-19 12:00:00.000000+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b2c3d4e5f6a7"
down_revision: str | None = "a1b2c3d4e5f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "road_lines",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("road_code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("road_class", sa.String(), nullable=False),
        sa.Column("color_hex", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "road_class IN ('expressway', 'major_road')",
            name="ck_road_lines_road_class",
        ),
        sa.CheckConstraint(
            "status IN ('operational', 'under_construction', 'planned', 'closed')",
            name="ck_road_lines_status",
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_road_lines_valid_window",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("road_code"),
    )
    op.create_index(
        "ix_road_lines_class_asof",
        "road_lines",
        ["road_class", "status", "effective_from", "effective_to"],
        unique=False,
    )

    op.create_table(
        "road_line_segments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("road_line_id", sa.Integer(), nullable=False),
        sa.Column("segment_order", sa.Integer(), nullable=False),
        sa.Column("min_lat", sa.Float(), nullable=False),
        sa.Column("max_lat", sa.Float(), nullable=False),
        sa.Column("min_lon", sa.Float(), nullable=False),
        sa.Column("max_lon", sa.Float(), nullable=False),
        sa.Column("start_lat", sa.Float(), nullable=False),
        sa.Column("start_lon", sa.Float(), nullable=False),
        sa.Column("end_lat", sa.Float(), nullable=False),
        sa.Column("end_lon", sa.Float(), nullable=False),
        sa.Column("path_json", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "status IN ('operational', 'under_construction', 'planned', 'closed')",
            name="ck_road_segments_status",
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_road_segments_valid_window",
        ),
        sa.CheckConstraint("min_lat <= max_lat", name="ck_road_segments_min_lat"),
        sa.CheckConstraint("min_lon <= max_lon", name="ck_road_segments_min_lon"),
        sa.ForeignKeyConstraint(
            ["road_line_id"],
            ["road_lines.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "road_line_id",
            "segment_order",
            "effective_from",
            name="uq_road_segments_line_order_from",
        ),
    )
    op.create_index(
        "ix_road_segments_bbox_asof",
        "road_line_segments",
        ["min_lat", "max_lat", "min_lon", "max_lon", "status", "effective_from", "effective_to"],
        unique=False,
    )
    op.create_index(
        "ix_road_segments_line_asof",
        "road_line_segments",
        ["road_line_id", "status", "effective_from", "effective_to"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_road_segments_line_asof", table_name="road_line_segments")
    op.drop_index("ix_road_segments_bbox_asof", table_name="road_line_segments")
    op.drop_table("road_line_segments")
    op.drop_index("ix_road_lines_class_asof", table_name="road_lines")
    op.drop_table("road_lines")
