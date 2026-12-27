"""purge stale sports_facility amenity data for clean re-ingestion

The initial sports_facility ingestion completed baseline but failed canonical
publication because sports_facility was missing from _AMENITY_DATASET_KEYS.
This left partial data with missing sports_subtype values.  Purge all sports
facility records so the next ingestion starts clean.

Revision ID: b4c6d8e0f2a3
Revises: a3b5c7d9e1f2
Create Date: 2026-03-18 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "b4c6d8e0f2a3"
down_revision = "a3b5c7d9e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()

    # Resolve the facility_type id for sports_facility.
    ft_id = bind.execute(
        sa.text("SELECT id FROM facility_types WHERE code = 'sports_facility'"),
    ).scalar_one_or_none()

    if ft_id is not None:
        # 1. Delete amenity_source_refs (child FK → amenities)
        bind.execute(
            sa.text(
                """
                DELETE FROM amenity_source_refs
                WHERE amenity_id IN (
                    SELECT id FROM amenities WHERE facility_type_id = :ft_id
                )
                """
            ),
            {"ft_id": ft_id},
        )
        # 2. Delete canonical amenity rows
        bind.execute(
            sa.text("DELETE FROM amenities WHERE facility_type_id = :ft_id"),
            {"ft_id": ft_id},
        )

    # 3. Delete baseline snapshots
    bind.execute(
        sa.text(
            "DELETE FROM geo_source_snapshots WHERE dataset_key = 'sports_facility'"
        ),
    )
    # 4. Delete ingestion freshness status
    bind.execute(
        sa.text(
            "DELETE FROM geodata_statuses WHERE family = 'sports_facility'"
        ),
    )


def downgrade() -> None:
    # Data-only migration; re-ingestion via the geodata pipeline restores
    # records.  No automated downgrade is necessary.
    pass
