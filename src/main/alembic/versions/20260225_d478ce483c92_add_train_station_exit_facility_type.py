"""add train_station_exit facility type

Revision ID: d478ce483c92
Revises: 99f4f685c823
Create Date: 2026-02-25 00:00:00.000000+00:00
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d478ce483c92"
down_revision: str | None = "99f4f685c823"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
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
                "id": 6,
                "code": "train_station_exit",
                "display_name": "Train station exit",
                "description": "MRT and LRT station exits.",
                "created_at": now,
                "updated_at": now,
            },
        ],
    )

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
                "id": 6,
                "facility_family_id": 6,
                "code": "train_station_exit",
                "display_name": "Train station exit",
                "description": "MRT and LRT station exits.",
                "created_at": now,
                "updated_at": now,
            },
        ],
    )

    # Sync serial sequences so new rows allocated after bulk insert use correct next id.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            sa.text(
                "SELECT setval(pg_get_serial_sequence('facility_families', 'id'), "
                "COALESCE((SELECT MAX(id) FROM facility_families), 1), true)"
            )
        )
        op.execute(
            sa.text(
                "SELECT setval(pg_get_serial_sequence('facility_types', 'id'), "
                "COALESCE((SELECT MAX(id) FROM facility_types), 1), true)"
            )
        )


def downgrade() -> None:
    op.execute("DELETE FROM facility_types WHERE code = 'train_station_exit'")
    op.execute("DELETE FROM facility_families WHERE code = 'train_station_exit'")
