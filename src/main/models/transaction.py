from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base

if TYPE_CHECKING:
    from main.models.property import Property


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    property_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("properties.id"),
        nullable=True,
        index=True,
    )
    project: Mapped[str] = mapped_column(String, nullable=False)
    address: Mapped[str | None] = mapped_column(String, nullable=True)
    size_sqft: Mapped[float | None] = mapped_column(Float, nullable=True)
    property_type: Mapped[str] = mapped_column(String, nullable=False)
    price_sgd: Mapped[float | None] = mapped_column(Float, nullable=True)
    rent_sgd: Mapped[float | None] = mapped_column(Float, nullable=True)
    psf: Mapped[float | None] = mapped_column(Float, nullable=True)
    contract_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    tenure: Mapped[str | None] = mapped_column(String, nullable=True)
    floor_level: Mapped[str | None] = mapped_column(String, nullable=True)
    district: Mapped[str | None] = mapped_column(String, nullable=True)
    source: Mapped[str] = mapped_column(String, nullable=False, default="URA")
    source_identifier: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    source_dataset_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    housing_segment: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_resolution_status: Mapped[str | None] = mapped_column(String, nullable=True)
    hdb_town: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    hdb_flat_type: Mapped[str | None] = mapped_column(String, nullable=True)
    hdb_block: Mapped[str | None] = mapped_column(String, nullable=True)
    hdb_street_name: Mapped[str | None] = mapped_column(String, nullable=True)
    hdb_storey_range: Mapped[str | None] = mapped_column(String, nullable=True)
    hdb_lease_commence_date: Mapped[str | None] = mapped_column(String, nullable=True)
    hdb_remaining_lease: Mapped[str | None] = mapped_column(String, nullable=True)
    hdb_flat_model: Mapped[str | None] = mapped_column(String, nullable=True)
    lease_commence_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    lease_total_years: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(UTC).replace(tzinfo=None)
    )
    canonical_property: Mapped[Property | None] = relationship(
        "Property", back_populates="transactions", lazy="selectin"
    )

    __table_args__ = (
        Index(
            "ix_transactions_project_property_type_contract_date",
            "project",
            "property_type",
            "contract_date",
        ),
    )
