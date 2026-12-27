from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base

if TYPE_CHECKING:
    from main.models.listing import Listing
    from main.models.user import User


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
    )
    listing_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("listings.id"),
        nullable=False,
    )
    tag: Mapped[str] = mapped_column(String, nullable=False)
    note: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(UTC).replace(tzinfo=None)
    )

    # Relationships
    user: Mapped[User] = relationship("User", back_populates="tags")
    listing: Mapped[Listing] = relationship("Listing", back_populates="tags")
