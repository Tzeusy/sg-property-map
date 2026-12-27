"""split school facility type into subtypes

Revision ID: 757d0e4a8cb6
Revises: 95521e466c8c
Create Date: 2026-03-18 00:00:00.000000
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "757d0e4a8cb6"
down_revision = "95521e466c8c"
branch_labels = None
depends_on = None


_SCHOOL_SUBTYPES: tuple[tuple[str, str, str], ...] = (
    ("primary_school", "Primary School", "Primary schools (ages 7-12)."),
    ("secondary_school", "Secondary School", "Secondary schools (ages 13-16)."),
    (
        "junior_college",
        "Junior College",
        "Junior colleges and centralised institutes (ages 17-18).",
    ),
    ("mixed_level", "Mixed Level", "Schools spanning multiple education levels."),
)


def upgrade() -> None:
    bind = op.get_bind()
    now = datetime.now(UTC).replace(tzinfo=None)

    # Get the school family ID.
    school_family_id = bind.execute(
        sa.text("SELECT id FROM facility_families WHERE code = 'school'"),
    ).scalar_one()

    # Get the old generic school FacilityType ID.
    old_school_type_id = bind.execute(
        sa.text("SELECT id FROM facility_types WHERE code = 'school'"),
    ).scalar_one_or_none()

    # Insert new subtype rows.
    subtype_ids: dict[str, int] = {}
    for code, display_name, description in _SCHOOL_SUBTYPES:
        existing_id = bind.execute(
            sa.text("SELECT id FROM facility_types WHERE code = :code"),
            {"code": code},
        ).scalar_one_or_none()
        if existing_id is not None:
            subtype_ids[code] = existing_id
            continue
        new_id = bind.execute(
            sa.text(
                """
                INSERT INTO facility_types (
                    facility_family_id, code, display_name, description,
                    created_at, updated_at
                )
                VALUES (
                    :facility_family_id, :code, :display_name, :description,
                    :created_at, :updated_at
                )
                RETURNING id
                """
            ),
            {
                "facility_family_id": school_family_id,
                "code": code,
                "display_name": display_name,
                "description": description,
                "created_at": now,
                "updated_at": now,
            },
        ).scalar_one()
        subtype_ids[code] = new_id

    # Remap existing school-typed amenities to mixed_level (safe default).
    if old_school_type_id is not None:
        mixed_level_id = subtype_ids["mixed_level"]
        bind.execute(
            sa.text(
                """
                UPDATE amenities
                SET facility_type_id = :new_id, updated_at = :now
                WHERE facility_type_id = :old_id
                """
            ),
            {"new_id": mixed_level_id, "old_id": old_school_type_id, "now": now},
        )

        # Delete the old generic school type.
        bind.execute(
            sa.text("DELETE FROM facility_types WHERE id = :id"),
            {"id": old_school_type_id},
        )

    # Update family description to reflect subtypes.
    bind.execute(
        sa.text(
            """
            UPDATE facility_families
            SET description = 'Schools by education level.', updated_at = :now
            WHERE id = :id
            """
        ),
        {"id": school_family_id, "now": now},
    )


def downgrade() -> None:
    bind = op.get_bind()
    now = datetime.now(UTC).replace(tzinfo=None)

    school_family_id = bind.execute(
        sa.text("SELECT id FROM facility_families WHERE code = 'school'"),
    ).scalar_one()

    # Re-create the generic school type.
    generic_id = bind.execute(
        sa.text(
            """
            INSERT INTO facility_types (
                facility_family_id, code, display_name, description,
                created_at, updated_at
            )
            VALUES (
                :facility_family_id, 'school', 'School',
                'Primary and secondary schools.',
                :created_at, :updated_at
            )
            RETURNING id
            """
        ),
        {
            "facility_family_id": school_family_id,
            "created_at": now,
            "updated_at": now,
        },
    ).scalar_one()

    # Remap all subtype amenities back to generic school.
    for code, _, _ in _SCHOOL_SUBTYPES:
        subtype_id = bind.execute(
            sa.text("SELECT id FROM facility_types WHERE code = :code"),
            {"code": code},
        ).scalar_one_or_none()
        if subtype_id is not None:
            bind.execute(
                sa.text(
                    "UPDATE amenities SET facility_type_id = :new_id "
                    "WHERE facility_type_id = :old_id"
                ),
                {"new_id": generic_id, "old_id": subtype_id},
            )
            bind.execute(
                sa.text("DELETE FROM facility_types WHERE id = :id"),
                {"id": subtype_id},
            )

    bind.execute(
        sa.text(
            """
            UPDATE facility_families
            SET description = 'Primary and secondary schools.', updated_at = :now
            WHERE id = :id
            """
        ),
        {"id": school_family_id, "now": now},
    )
