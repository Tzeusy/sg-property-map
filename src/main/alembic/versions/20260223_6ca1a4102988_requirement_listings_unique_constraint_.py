"""requirement_listings unique constraint on requirement_id listing_id

Revision ID: 6ca1a4102988
Revises: 0001
Create Date: 2026-02-23 22:38:16.195913+00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '6ca1a4102988'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Remove duplicate rows before adding unique constraint — keep the
    # earliest match (lowest id) for each (requirement_id, listing_id) pair.
    op.execute(sa.text("""
        DELETE FROM requirement_listings
        WHERE id NOT IN (
            SELECT MIN(id)
            FROM requirement_listings
            GROUP BY requirement_id, listing_id
        )
    """))
    op.drop_index(
        op.f('ix_requirement_listings_requirement_id_listing_id'),
        table_name='requirement_listings',
    )
    op.create_unique_constraint(
        'uq_requirement_listings_requirement_id_listing_id',
        'requirement_listings',
        ['requirement_id', 'listing_id'],
    )


def downgrade() -> None:
    op.drop_constraint(
        'uq_requirement_listings_requirement_id_listing_id',
        'requirement_listings',
        type_='unique',
    )
    op.create_index(
        op.f('ix_requirement_listings_requirement_id_listing_id'),
        'requirement_listings',
        ['requirement_id', 'listing_id'],
        unique=False,
    )
