"""merge five parallel heads into single lineage

Revision ID: 99f4f685c823
Revises: ce3f08a4d0ef, 39c4d6e34d1f, 6bb81aabf1b7, c2b20f8b4a1d, e8c4b6b7d9f1
Create Date: 2026-02-24 07:48:49.527519+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = '99f4f685c823'
down_revision: str | Sequence[str] | None = (
    'ce3f08a4d0ef',
    '39c4d6e34d1f',
    '6bb81aabf1b7',
    'c2b20f8b4a1d',
    'e8c4b6b7d9f1',
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
