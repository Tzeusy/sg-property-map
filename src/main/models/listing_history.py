from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base

if TYPE_CHECKING:
    from main.models.listing import Listing
    from main.models.run import Run


class ListingHistory(Base):
    __tablename__ = "listing_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("listings.id"),
        nullable=False,
    )
    run_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("runs.id"),
        nullable=False,
    )
    rent_sgd: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_sgd: Mapped[float | None] = mapped_column(Float, nullable=True)
    size_sqft: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    seen_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(UTC).replace(tzinfo=None)
    )

    # Relationships
    listing: Mapped[Listing] = relationship("Listing", back_populates="histories")
    run: Mapped[Run] = relationship("Run", back_populates="listing_histories")

    __table_args__ = (
        Index("ix_listing_history_listing_id_seen_at", "listing_id", "seen_at"),
    )
