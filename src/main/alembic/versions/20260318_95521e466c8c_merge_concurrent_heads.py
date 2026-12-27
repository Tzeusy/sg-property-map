"""merge concurrent heads

Revision ID: 95521e466c8c
Revises: b3e4f5a6c7d8, b4c6d8e0f2a3
Create Date: 2026-03-18 05:53:26.890423+00:00
"""
from __future__ import annotations

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "95521e466c8c"
down_revision: str | Sequence[str] | None = ("b3e4f5a6c7d8", "b4c6d8e0f2a3")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
