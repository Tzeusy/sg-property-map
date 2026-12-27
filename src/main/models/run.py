from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base

if TYPE_CHECKING:
    from main.models.listing_history import ListingHistory
    from main.models.requirement import Requirement
    from main.models.source import Source


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sources.id"),
        nullable=False,
    )
    requirement_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("requirements.id"),
        nullable=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(UTC).replace(tzinfo=None)
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    listing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    challenge_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(String, nullable=True)

    # Relationships
    source: Mapped[Source] = relationship("Source", back_populates="runs")
    requirement: Mapped[Requirement | None] = relationship(
        "Requirement", back_populates="runs"
    )
    listing_histories: Mapped[list[ListingHistory]] = relationship(
        "ListingHistory", back_populates="run", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_runs_source_id_started_at", "source_id", "started_at"),
    )
