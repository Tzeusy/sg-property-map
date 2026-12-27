from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from main.models.requirement import Requirement
    from main.models.tag import Tag
    from main.models.user_landmark import UserLandmark
    from main.models.user_secret import UserSecret


RESERVED_DEFAULT_PROFILE_DISPLAY_NAME = "_default"


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    email: Mapped[str | None] = mapped_column(String, nullable=True)
    telegram_user_id: Mapped[str | None] = mapped_column(String, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String, nullable=True)

    # Relationships
    requirements: Mapped[list[Requirement]] = relationship(
        "Requirement", back_populates="user", lazy="selectin"
    )
    tags: Mapped[list[Tag]] = relationship(
        "Tag", back_populates="user", lazy="selectin"
    )
    landmarks: Mapped[list[UserLandmark]] = relationship(
        "UserLandmark",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    secrets: Mapped[list[UserSecret]] = relationship(
        "UserSecret", back_populates="user", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_users_telegram_user_id", "telegram_user_id", unique=True),
    )
