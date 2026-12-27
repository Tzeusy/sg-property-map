"""purge preschool and childcare amenity data with kml_N placeholder names

The ECDA preschool and childcare GeoJSON from data.gov.sg uses KML-converted
features where the Name property is a placeholder like kml_1 and real
attributes (CENTRE_NAME, CENTRE_CODE) are embedded in an HTML table inside
the Description property.  The ETL was missing a normalization step to extract
these fields, so all ingested records have kml_N as their name.

Purge all preschool and childcare amenity records so the next ingestion
starts clean with correct names extracted from the Description HTML.

Revision ID: c5d7e9f1a3b5
Revises: 757d0e4a8cb6
Create Date: 2026-03-18 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "c5d7e9f1a3b5"
down_revision = "757d0e4a8cb6"
branch_labels = None
depends_on = None

_FACILITY_TYPE_CODES = ("preschool", "childcare")


def upgrade() -> None:
    bind = op.get_bind()

    for code in _FACILITY_TYPE_CODES:
        ft_id = bind.execute(
            sa.text("SELECT id FROM facility_types WHERE code = :code"),
            {"code": code},
        ).scalar_one_or_none()

        if ft_id is not None:
            # 1. Delete amenity_source_refs (child FK -> amenities)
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
                "DELETE FROM geo_source_snapshots WHERE dataset_key = :code"
            ),
            {"code": code},
        )
        # 4. Delete ingestion freshness status
        bind.execute(
            sa.text(
                "DELETE FROM geodata_statuses WHERE family = :code"
            ),
            {"code": code},
        )


def downgrade() -> None:
    # Data-only migration; re-ingestion via the geodata pipeline restores
    # records.  No automated downgrade is necessary.
    pass
