"""add community facility families and types

Revision ID: 7d31f4ab9e22
Revises: c1a7e5b2d4a9
Create Date: 2026-03-17 00:00:00.000000
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "7d31f4ab9e22"
down_revision = "c1a7e5b2d4a9"
branch_labels = None
depends_on = None


_FACILITY_ROWS: tuple[tuple[str, str, str], ...] = (
    ("school", "School", "Primary and secondary schools."),
    ("preschool", "Preschool", "Preschool and kindergarten centres."),
    ("childcare", "Childcare", "Childcare centres."),
    ("hospital", "Hospital", "Hospitals and medical campuses."),
    ("park", "Park", "Public parks and gardens."),
)


def upgrade() -> None:
    bind = op.get_bind()
    now = datetime.now(UTC).replace(tzinfo=None)

    for code, display_name, description in _FACILITY_ROWS:
        family_id = bind.execute(
            sa.text("SELECT id FROM facility_families WHERE code = :code"),
            {"code": code},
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
                    "code": code,
                    "display_name": display_name,
                    "description": description,
                    "created_at": now,
                    "updated_at": now,
                },
            ).scalar_one()

        type_id = bind.execute(
            sa.text("SELECT id FROM facility_types WHERE code = :code"),
            {"code": code},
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
                    "code": code,
                    "display_name": display_name,
                    "description": description,
                    "created_at": now,
                    "updated_at": now,
                },
            )


def downgrade() -> None:
    bind = op.get_bind()
    for code, _, _ in _FACILITY_ROWS:
        bind.execute(
            sa.text("DELETE FROM facility_types WHERE code = :code"),
            {"code": code},
        )
        bind.execute(
            sa.text("DELETE FROM facility_families WHERE code = :code"),
            {"code": code},
        )
