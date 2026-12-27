"""add police_station facility family and type

Revision ID: c1a7e5b2d4a9
Revises: 3f9a8b6e1c2d
Create Date: 2026-03-17 00:00:00.000000
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "c1a7e5b2d4a9"
down_revision = "3f9a8b6e1c2d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    now = datetime.now(UTC).replace(tzinfo=None)

    family_id = bind.execute(
        sa.text("SELECT id FROM facility_families WHERE code = :code"),
        {"code": "police_station"},
    ).scalar_one_or_none()
    if family_id is None:
        family_id = bind.execute(
            sa.text(
                """
                INSERT INTO facility_families (
                    code,
                    display_name,
                    description,
                    created_at,
                    updated_at
                )
                VALUES (:code, :display_name, :description, :created_at, :updated_at)
                RETURNING id
                """
            ),
            {
                "code": "police_station",
                "display_name": "Police station",
                "description": "Public police stations and neighbourhood police posts.",
                "created_at": now,
                "updated_at": now,
            },
        ).scalar_one()

    type_id = bind.execute(
        sa.text("SELECT id FROM facility_types WHERE code = :code"),
        {"code": "police_station"},
    ).scalar_one_or_none()
    if type_id is None:
        bind.execute(
            sa.text(
                """
                INSERT INTO facility_types (
                    facility_family_id,
                    code,
                    display_name,
                    description,
                    created_at,
                    updated_at
                )
                VALUES (
                    :facility_family_id,
                    :code,
                    :display_name,
                    :description,
                    :created_at,
                    :updated_at
                )
                """
            ),
            {
                "facility_family_id": family_id,
                "code": "police_station",
                "display_name": "Police station",
                "description": "Public police stations and neighbourhood police posts.",
                "created_at": now,
                "updated_at": now,
            },
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM facility_types WHERE code = :code"),
        {"code": "police_station"},
    )
    bind.execute(
        sa.text("DELETE FROM facility_families WHERE code = :code"),
        {"code": "police_station"},
    )
