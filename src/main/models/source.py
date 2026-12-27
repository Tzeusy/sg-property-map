from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base

if TYPE_CHECKING:
    from main.models.listing import Listing
    from main.models.run import Run


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    source_identifier: Mapped[str | None] = mapped_column(String, nullable=True)
    dataset_id: Mapped[str | None] = mapped_column(String, nullable=True)
    dataset_family: Mapped[str | None] = mapped_column(String, nullable=True)
    extraction_method: Mapped[str | None] = mapped_column(String, nullable=True)
    refresh_cadence: Mapped[str | None] = mapped_column(String, nullable=True)
    license_name: Mapped[str | None] = mapped_column(String, nullable=True)
    license_url: Mapped[str | None] = mapped_column(String, nullable=True)
    type: Mapped[str] = mapped_column(String, nullable=False)
    compliance_mode: Mapped[str | None] = mapped_column(String, nullable=True)
    collection_strategy: Mapped[str] = mapped_column(String, nullable=False)
    base_url: Mapped[str | None] = mapped_column(String, nullable=True)
    rate_limit_rpm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Relationships
    runs: Mapped[list[Run]] = relationship(
        "Run", back_populates="source", lazy="selectin"
    )
    listings: Mapped[list[Listing]] = relationship(
        "Listing", back_populates="source", lazy="selectin"
    )
