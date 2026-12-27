from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from main.models.user import User
    from main.models.user_secret_version import UserSecretVersion


class UserSecret(TimestampMixin, Base):
    __tablename__ = "user_secrets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    secret_name: Mapped[str] = mapped_column(String, nullable=False)
    active_version_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("user_secret_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_validation_error: Mapped[str | None] = mapped_column(String, nullable=True)

    # Relationships
    user: Mapped[User] = relationship("User", back_populates="secrets")
    versions: Mapped[list[UserSecretVersion]] = relationship(
        "UserSecretVersion",
        back_populates="secret",
        lazy="selectin",
        cascade="all, delete-orphan",
        foreign_keys="UserSecretVersion.user_secret_id",
        order_by="UserSecretVersion.version",
    )
    active_version: Mapped[UserSecretVersion | None] = relationship(
        "UserSecretVersion",
        lazy="selectin",
        foreign_keys=[active_version_id],
        post_update=True,
        uselist=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "secret_name",
            name="uq_user_secrets_user_id_secret_name",
        ),
        Index("ix_user_secrets_user_id_secret_name", "user_id", "secret_name"),
        Index("ix_user_secrets_active_version_id", "active_version_id", unique=True),
    )
