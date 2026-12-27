from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from main.models.user_secret import UserSecret


class UserSecretVersion(TimestampMixin, Base):
    __tablename__ = "user_secret_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_secret_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("user_secrets.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    encrypted_value: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    auth_tag: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_version: Mapped[str] = mapped_column(String, nullable=False, default="v1")

    # Relationships
    secret: Mapped[UserSecret] = relationship(
        "UserSecret",
        back_populates="versions",
        lazy="selectin",
        foreign_keys=[user_secret_id],
    )

    __table_args__ = (
        UniqueConstraint(
            "user_secret_id",
            "version",
            name="uq_user_secret_versions_secret_id_version",
        ),
        Index(
            "ix_user_secret_versions_secret_id_created_at",
            "user_secret_id",
            "created_at",
        ),
        Index(
            "ix_user_secret_versions_secret_id_version",
            "user_secret_id",
            "version",
        ),
    )
