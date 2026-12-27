"""add canonical geodata schema

Revision ID: ce3f08a4d0ef
Revises: 6ca1a4102988
Create Date: 2026-02-23 23:45:08.022526+00:00
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "ce3f08a4d0ef"
down_revision: str | None = "6ca1a4102988"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LIFECYCLE_STATUS_CHECK = (
    "status IN ('operational', 'under_construction', 'planned', 'closed')"
)


def _sync_postgres_serial_sequence(table_name: str) -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        sa.text(
            f"SELECT setval(pg_get_serial_sequence('{table_name}', 'id'), "
            f"COALESCE((SELECT MAX(id) FROM {table_name}), 1), true)"
        )
    )


def upgrade() -> None:
    op.create_table(
        "facility_families",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    op.create_table(
        "facility_types",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("facility_family_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["facility_family_id"], ["facility_families.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("ix_facility_types_family_id", "facility_types", ["facility_family_id"])

    op.create_table(
        "amenities",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("amenity_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("facility_type_id", sa.Integer(), nullable=False),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("primary_source_system", sa.String(), nullable=False),
        sa.Column("primary_source_reference", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(_LIFECYCLE_STATUS_CHECK, name="ck_amenities_status"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_amenities_valid_window",
        ),
        sa.ForeignKeyConstraint(["facility_type_id"], ["facility_types.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("amenity_id"),
    )
    op.create_index(
        "ix_amenities_bbox_asof",
        "amenities",
        ["lat", "lon", "status", "effective_from", "effective_to"],
    )
    op.create_index(
        "ix_amenities_type_bbox_asof",
        "amenities",
        ["facility_type_id", "lat", "lon", "status", "effective_from", "effective_to"],
    )

    op.create_table(
        "amenity_source_refs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("amenity_id", sa.Integer(), nullable=False),
        sa.Column("source_system", sa.String(), nullable=False),
        sa.Column("source_reference", sa.String(), nullable=False),
        sa.Column("source_payload", sa.JSON(), nullable=True),
        sa.Column("observed_name", sa.String(), nullable=True),
        sa.Column("observed_lat", sa.Float(), nullable=True),
        sa.Column("observed_lon", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(_LIFECYCLE_STATUS_CHECK, name="ck_amenity_src_refs_status"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_amenity_src_refs_valid_window",
        ),
        sa.ForeignKeyConstraint(["amenity_id"], ["amenities.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_system",
            "source_reference",
            "effective_from",
            name="uq_amenity_src_ref_version",
        ),
    )
    op.create_index(
        "ix_amenity_src_ref_lookup",
        "amenity_source_refs",
        ["source_system", "source_reference"],
    )
    op.create_index(
        "ix_amenity_src_ref_asof",
        "amenity_source_refs",
        ["source_system", "source_reference", "status", "effective_from", "effective_to"],
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION enforce_amenity_src_ref_non_overlap()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM amenity_source_refs AS existing
                WHERE existing.source_system = NEW.source_system
                    AND existing.source_reference = NEW.source_reference
                    AND existing.id <> COALESCE(NEW.id, -1)
                    AND COALESCE(existing.effective_to, DATE '9999-12-31') > NEW.effective_from
                    AND COALESCE(NEW.effective_to, DATE '9999-12-31') > existing.effective_from
            ) THEN
                RAISE EXCEPTION USING
                    ERRCODE = '23514',
                    MESSAGE = format(
                        'overlapping validity window for source %s/%s',
                        NEW.source_system,
                        NEW.source_reference
                    );
            END IF;

            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_amenity_src_ref_non_overlap
        BEFORE INSERT OR UPDATE ON amenity_source_refs
        FOR EACH ROW
        EXECUTE FUNCTION enforce_amenity_src_ref_non_overlap();
        """
    )

    op.create_table(
        "rail_lines",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("line_code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("color_hex", sa.String(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(_LIFECYCLE_STATUS_CHECK, name="ck_rail_lines_status"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_rail_lines_valid_window",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("line_code"),
    )
    op.create_index(
        "ix_rail_lines_asof",
        "rail_lines",
        ["status", "effective_from", "effective_to"],
    )

    op.create_table(
        "rail_line_segments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("rail_line_id", sa.Integer(), nullable=False),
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
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(_LIFECYCLE_STATUS_CHECK, name="ck_rail_segments_status"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_rail_segments_valid_window",
        ),
        sa.CheckConstraint("min_lat <= max_lat", name="ck_rail_segments_min_lat"),
        sa.CheckConstraint("min_lon <= max_lon", name="ck_rail_segments_min_lon"),
        sa.ForeignKeyConstraint(["rail_line_id"], ["rail_lines.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "rail_line_id",
            "segment_order",
            "effective_from",
            name="uq_rail_segments_line_order_from",
        ),
    )
    op.create_index(
        "ix_rail_segments_bbox_asof",
        "rail_line_segments",
        ["min_lat", "max_lat", "min_lon", "max_lon", "status", "effective_from", "effective_to"],
    )
    op.create_index(
        "ix_rail_segments_line_asof",
        "rail_line_segments",
        ["rail_line_id", "status", "effective_from", "effective_to"],
    )

    op.create_table(
        "rail_stations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("station_code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(_LIFECYCLE_STATUS_CHECK, name="ck_rail_stations_status"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_rail_stations_valid_window",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("station_code"),
    )
    op.create_index(
        "ix_rail_stations_bbox_asof",
        "rail_stations",
        ["lat", "lon", "status", "effective_from", "effective_to"],
    )

    op.create_table(
        "rail_station_lines",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("rail_station_id", sa.Integer(), nullable=False),
        sa.Column("rail_line_id", sa.Integer(), nullable=False),
        sa.Column("line_order", sa.Integer(), nullable=True),
        sa.Column("is_interchange", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(_LIFECYCLE_STATUS_CHECK, name="ck_station_lines_status"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_station_lines_valid_window",
        ),
        sa.ForeignKeyConstraint(["rail_line_id"], ["rail_lines.id"]),
        sa.ForeignKeyConstraint(["rail_station_id"], ["rail_stations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "rail_station_id",
            "rail_line_id",
            "effective_from",
            name="uq_station_lines_station_line_from",
        ),
    )
    op.create_index(
        "ix_station_lines_station_asof",
        "rail_station_lines",
        ["rail_station_id", "status", "effective_from", "effective_to"],
    )
    op.create_index(
        "ix_station_lines_line_asof",
        "rail_station_lines",
        ["rail_line_id", "status", "effective_from", "effective_to"],
    )

    now = datetime.now(UTC).replace(tzinfo=None)
    facility_families_table = sa.table(
        "facility_families",
        sa.column("id", sa.Integer()),
        sa.column("code", sa.String()),
        sa.column("display_name", sa.String()),
        sa.column("description", sa.String()),
        sa.column("created_at", sa.DateTime()),
        sa.column("updated_at", sa.DateTime()),
    )
    op.bulk_insert(
        facility_families_table,
        [
            {
                "id": 1,
                "code": "train_station",
                "display_name": "Train station",
                "description": "MRT and LRT stations.",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": 2,
                "code": "bus_stop",
                "display_name": "Bus stop",
                "description": "Public bus stop locations.",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": 3,
                "code": "hawker_centre",
                "display_name": "Hawker centre",
                "description": "Public food centres.",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": 4,
                "code": "shopping_mall",
                "display_name": "Shopping mall",
                "description": "Retail shopping malls.",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": 5,
                "code": "supermarket",
                "display_name": "Supermarket",
                "description": "Grocery supermarket outlets.",
                "created_at": now,
                "updated_at": now,
            },
        ],
    )
    _sync_postgres_serial_sequence("facility_families")

    facility_types_table = sa.table(
        "facility_types",
        sa.column("id", sa.Integer()),
        sa.column("facility_family_id", sa.Integer()),
        sa.column("code", sa.String()),
        sa.column("display_name", sa.String()),
        sa.column("description", sa.String()),
        sa.column("created_at", sa.DateTime()),
        sa.column("updated_at", sa.DateTime()),
    )
    op.bulk_insert(
        facility_types_table,
        [
            {
                "id": 1,
                "facility_family_id": 1,
                "code": "train_station",
                "display_name": "Train station",
                "description": "MRT and LRT stations.",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": 2,
                "facility_family_id": 2,
                "code": "bus_stop",
                "display_name": "Bus stop",
                "description": "Public bus stop locations.",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": 3,
                "facility_family_id": 3,
                "code": "hawker_centre",
                "display_name": "Hawker centre",
                "description": "Public food centres.",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": 4,
                "facility_family_id": 4,
                "code": "shopping_mall",
                "display_name": "Shopping mall",
                "description": "Retail shopping malls.",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": 5,
                "facility_family_id": 5,
                "code": "supermarket",
                "display_name": "Supermarket",
                "description": "Grocery supermarket outlets.",
                "created_at": now,
                "updated_at": now,
            },
        ],
    )
    _sync_postgres_serial_sequence("facility_types")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_amenity_src_ref_non_overlap ON amenity_source_refs")
    op.execute("DROP FUNCTION IF EXISTS enforce_amenity_src_ref_non_overlap")

    op.drop_table("rail_station_lines")
    op.drop_table("rail_stations")
    op.drop_table("rail_line_segments")
    op.drop_table("rail_lines")
    op.drop_table("amenity_source_refs")
    op.drop_table("amenities")
    op.drop_table("facility_types")
    op.drop_table("facility_families")
