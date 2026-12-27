"""add user-scoped secrets schema and default profile bootstrap

Revision ID: 39c4d6e34d1f
Revises: 6ca1a4102988
Create Date: 2026-02-24 06:00:00.000000+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "39c4d6e34d1f"
down_revision: str | None = "6ca1a4102988"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_secrets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("secret_name", sa.String(), nullable=False),
        sa.Column("active_version_id", sa.Integer(), nullable=True),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("last_validation_error", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "secret_name",
            name="uq_user_secrets_user_id_secret_name",
        ),
    )
    op.create_index(
        "ix_user_secrets_user_id_secret_name",
        "user_secrets",
        ["user_id", "secret_name"],
    )
    op.create_index(
        "ix_user_secrets_active_version_id",
        "user_secrets",
        ["active_version_id"],
        unique=True,
    )

    op.create_table(
        "user_secret_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_secret_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("encrypted_value", sa.LargeBinary(), nullable=False),
        sa.Column("nonce", sa.LargeBinary(), nullable=False),
        sa.Column("auth_tag", sa.LargeBinary(), nullable=False),
        sa.Column("key_version", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_secret_id"],
            ["user_secrets.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_secret_id",
            "version",
            name="uq_user_secret_versions_secret_id_version",
        ),
    )
    op.create_index(
        "ix_user_secret_versions_secret_id_created_at",
        "user_secret_versions",
        ["user_secret_id", "created_at"],
    )
    op.create_index(
        "ix_user_secret_versions_secret_id_version",
        "user_secret_versions",
        ["user_secret_id", "version"],
    )

    op.create_foreign_key(
        "fk_user_secrets_active_version_id",
        "user_secrets",
        "user_secret_versions",
        ["active_version_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # Ensure only one reserved fallback owner exists in the users table.
    op.create_index(
        "uq_users_reserved_default_profile",
        "users",
        [sa.text("display_name")],
        unique=True,
        postgresql_where=sa.text("display_name = '_default'"),
    )

    # Seed the reserved fallback owner profile in an idempotent manner.
    op.execute(
        sa.text(
            """
            INSERT INTO users (display_name, email, telegram_user_id, created_at, updated_at)
            SELECT :display_name, NULL, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            WHERE NOT EXISTS (
                SELECT 1
                FROM users
                WHERE display_name = :display_name
            )
            """
        ).bindparams(display_name="_default")
    )


def downgrade() -> None:
    op.drop_index("uq_users_reserved_default_profile", table_name="users")
    op.drop_constraint(
        "fk_user_secrets_active_version_id",
        "user_secrets",
        type_="foreignkey",
    )
    op.drop_table("user_secret_versions")
    op.drop_index("ix_user_secrets_active_version_id", table_name="user_secrets")
    op.drop_index("ix_user_secrets_user_id_secret_name", table_name="user_secrets")
    op.drop_table("user_secrets")
