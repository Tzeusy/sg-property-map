"""add indexes on transactions.size_sqft and transactions.contract_date

Revision ID: f3a4b5c6d7e8
Revises: e2f3a4b5c6d7
Create Date: 2026-03-19 00:00:00.000000+00:00
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3a4b5c6d7e8"
down_revision: str | None = "e2f3a4b5c6d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_transactions_size_sqft",
        "transactions",
        ["size_sqft"],
        unique=False,
    )
    op.create_index(
        "ix_transactions_contract_date",
        "transactions",
        ["contract_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_transactions_contract_date", table_name="transactions")
    op.drop_index("ix_transactions_size_sqft", table_name="transactions")
