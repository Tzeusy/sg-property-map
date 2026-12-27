"""add property resolver trigram indexes

Revision ID: 2e3b82dcbd4d
Revises: 7c2f6d9e8a11
Create Date: 2026-03-13 05:46:37.808094+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "2e3b82dcbd4d"
down_revision: str | None = "7c2f6d9e8a11"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_index(
        "ix_properties_normalized_name_key_trgm",
        "properties",
        ["normalized_name_key"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"normalized_name_key": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_property_aliases_normalized_alias_key_trgm",
        "property_aliases",
        ["normalized_alias_key"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"normalized_alias_key": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index(
        "ix_property_aliases_normalized_alias_key_trgm",
        table_name="property_aliases",
    )
    op.drop_index(
        "ix_properties_normalized_name_key_trgm",
        table_name="properties",
    )
