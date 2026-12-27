"""add property catalog

Revision ID: 7c2f6d9e8a11
Revises: c4d29f9b81d2
Create Date: 2026-03-12 00:00:00.000000+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c2f6d9e8a11"
down_revision: str | None = "c4d29f9b81d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "properties",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("canonical_name", sa.String(), nullable=False),
        sa.Column("normalized_name_key", sa.String(), nullable=False),
        sa.Column("address", sa.String(), nullable=True),
        sa.Column("district", sa.Integer(), nullable=True),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lon", sa.Float(), nullable=True),
        sa.Column("tenure", sa.String(), nullable=True),
        sa.Column("property_class", sa.String(), nullable=True),
        sa.Column("resolution_status", sa.String(), nullable=False),
        sa.Column("coordinate_source", sa.String(), nullable=True),
        sa.Column("primary_source", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("normalized_name_key"),
    )
    op.create_table(
        "property_aliases",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("property_id", sa.Integer(), nullable=False),
        sa.Column("alias", sa.String(), nullable=False),
        sa.Column("normalized_alias_key", sa.String(), nullable=False),
        sa.Column("source_system", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["property_id"], ["properties.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("normalized_alias_key"),
    )
    op.create_index(
        "ix_property_aliases_property_id",
        "property_aliases",
        ["property_id"],
    )
    op.add_column("listings", sa.Column("property_id", sa.Integer(), nullable=True))
    op.add_column("transactions", sa.Column("property_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_listings_property_id_properties",
        "listings",
        "properties",
        ["property_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_transactions_property_id_properties",
        "transactions",
        "properties",
        ["property_id"],
        ["id"],
    )
    op.create_index("ix_listings_property_id", "listings", ["property_id"])
    op.create_index("ix_transactions_property_id", "transactions", ["property_id"])


def downgrade() -> None:
    op.drop_index("ix_transactions_property_id", table_name="transactions")
    op.drop_index("ix_listings_property_id", table_name="listings")
    op.drop_constraint(
        "fk_transactions_property_id_properties",
        "transactions",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_listings_property_id_properties",
        "listings",
        type_="foreignkey",
    )
    op.drop_column("transactions", "property_id")
    op.drop_column("listings", "property_id")
    op.drop_index("ix_property_aliases_property_id", table_name="property_aliases")
    op.drop_table("property_aliases")
    op.drop_table("properties")
