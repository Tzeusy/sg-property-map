from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Literal

from sqlalchemy import DateTime, Float, Integer, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from main.models.listing import Listing
    from main.models.property_alias import PropertyAlias
    from main.models.transaction import Transaction

ResolutionStatus = Literal["verified", "inferred", "unresolved"]


class Property(Base, TimestampMixin):
    __tablename__ = "properties"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    canonical_name: Mapped[str] = mapped_column(String, nullable=False)
    normalized_name_key: Mapped[str] = mapped_column(
        String, nullable=False, unique=True
    )
    address: Mapped[str | None] = mapped_column(String, nullable=True)
    district: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    tenure: Mapped[str | None] = mapped_column(String, nullable=True)
    lease_commence_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    lease_total_years: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    property_class: Mapped[str | None] = mapped_column(String, nullable=True)
    resolution_status: Mapped[str] = mapped_column(String, nullable=False)
    coordinate_source: Mapped[str | None] = mapped_column(String, nullable=True)
    primary_source: Mapped[str] = mapped_column(String, nullable=False)
    geocode_status: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default="pending",
    )
    geocode_onemap_failures: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    geocode_nominatim_failures: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    geocode_last_attempted_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
    )
    geocode_next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
    )

    aliases: Mapped[list[PropertyAlias]] = relationship(
        "PropertyAlias", back_populates="property_row", lazy="selectin"
    )
    listings: Mapped[list[Listing]] = relationship(
        "Listing", back_populates="canonical_property", lazy="selectin"
    )
    transactions: Mapped[list[Transaction]] = relationship(
        "Transaction", back_populates="canonical_property", lazy="selectin"
    )
