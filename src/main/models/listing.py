from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base

if TYPE_CHECKING:
    from main.models.listing_history import ListingHistory
    from main.models.property import Property
    from main.models.requirement_listing import RequirementListing
    from main.models.source import Source
    from main.models.tag import Tag

# Liveness status values for `Listing.liveness_status`.
# - "active": listing is presumed live (last seen recently or not yet swept)
# - "stale_pending": listing has not appeared in recent runs and liveness checks
#   are failing; it is excluded from default live views pending further sweeps
# - "delisted": listing was confirmed removed from the source portal
LivenessStatus = Literal["active", "stale_pending", "delisted"]

LIVENESS_ACTIVE: LivenessStatus = "active"
LIVENESS_STALE_PENDING: LivenessStatus = "stale_pending"
LIVENESS_DELISTED: LivenessStatus = "delisted"


class Listing(Base):
    __tablename__ = "listings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fingerprint: Mapped[str] = mapped_column(String, nullable=False)
    source_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sources.id"),
        nullable=False,
    )
    property_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("properties.id"),
        nullable=True,
        index=True,
    )
    url: Mapped[str] = mapped_column(String, nullable=False)
    project: Mapped[str] = mapped_column(String, nullable=False)
    address: Mapped[str | None] = mapped_column(String, nullable=True)
    size_sqft: Mapped[float | None] = mapped_column(Float, nullable=True)
    property_type: Mapped[str] = mapped_column(String, nullable=False)
    rent_sgd: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_sgd: Mapped[float | None] = mapped_column(Float, nullable=True)
    bedrooms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    study: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    psf: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(UTC).replace(tzinfo=None)
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(UTC).replace(tzinfo=None)
    )
    # Liveness tracking: set by the liveness sweep and delta detection.
    # NULL means the listing has not yet been evaluated (treated as "active").
    liveness_status: Mapped[str | None] = mapped_column(
        String, nullable=True, default=None
    )
    # Timestamp of the most recent liveness check for this listing.
    liveness_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, default=None
    )

    # Relationships
    source: Mapped[Source] = relationship("Source", back_populates="listings")
    histories: Mapped[list[ListingHistory]] = relationship(
        "ListingHistory", back_populates="listing", lazy="selectin"
    )
    tags: Mapped[list[Tag]] = relationship(
        "Tag", back_populates="listing", lazy="selectin"
    )
    canonical_property: Mapped[Property | None] = relationship(
        "Property", back_populates="listings", lazy="selectin"
    )
    requirement_listings: Mapped[list[RequirementListing]] = relationship(
        "RequirementListing", back_populates="listing", lazy="selectin"
    )

    @property
    def source_name(self) -> str:
        """Human-readable source name for API consumers."""
        return self.source.name

    @property
    def listing_side(self) -> str:
        """Canonical rent/buy side derived from persisted price columns."""
        if self.rent_sgd is not None:
            return "rent"
        if self.price_sgd is not None:
            return "buy"
        return "unknown"

    __table_args__ = (
        Index("ix_listings_fingerprint", "fingerprint", unique=True),
        Index("ix_listings_project", "project"),
        Index("ix_listings_property_type", "property_type"),
    )
