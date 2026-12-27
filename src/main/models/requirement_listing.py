from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base

if TYPE_CHECKING:
    from main.models.listing import Listing
    from main.models.requirement import Requirement


class RequirementListing(Base):
    __tablename__ = "requirement_listings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    requirement_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("requirements.id"),
        nullable=False,
    )
    listing_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("listings.id"),
        nullable=False,
    )
    matched_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(UTC).replace(tzinfo=None)
    )
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    psf_vs_listing_benchmark_pct: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )
    psf_vs_market_benchmark_pct: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )
    market_benchmark_psf: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_benchmark_txn_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    is_deal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    delisted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Relationships
    requirement: Mapped[Requirement] = relationship(
        "Requirement", back_populates="requirement_listings"
    )
    listing: Mapped[Listing] = relationship(
        "Listing", back_populates="requirement_listings"
    )

    __table_args__ = (
        UniqueConstraint(
            "requirement_id",
            "listing_id",
            name="uq_requirement_listings_requirement_id_listing_id",
        ),
    )
