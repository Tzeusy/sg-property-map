from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from main.models.property import Property


class HeatmapAccessibilityRun(TimestampMixin, Base):
    """One deterministic accessibility precompute run."""

    __tablename__ = "heatmap_accessibility_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    inputs_fingerprint: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    train_weight: Mapped[float] = mapped_column(Float, nullable=False)
    bus_weight: Mapped[float] = mapped_column(Float, nullable=False)
    facilities_weight: Mapped[float] = mapped_column(Float, nullable=False)
    train_radius_m: Mapped[float] = mapped_column(Float, nullable=False)
    bus_radius_m: Mapped[float] = mapped_column(Float, nullable=False)
    facilities_radius_m: Mapped[float] = mapped_column(Float, nullable=False)
    score_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    scores: Mapped[list[HeatmapAccessibilityScore]] = relationship(
        "HeatmapAccessibilityScore",
        back_populates="run",
        lazy="selectin",
        cascade="all, delete-orphan",
    )


class HeatmapAccessibilityScore(TimestampMixin, Base):
    """Per-property accessibility score emitted by a precompute run."""

    __tablename__ = "heatmap_accessibility_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("heatmap_accessibility_runs.id"),
        nullable=False,
    )
    property_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("properties.id"),
        nullable=False,
    )
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    train_proximity: Mapped[float] = mapped_column(Float, nullable=False)
    bus_proximity: Mapped[float] = mapped_column(Float, nullable=False)
    facilities_proximity: Mapped[float] = mapped_column(Float, nullable=False)
    accessibility_score: Mapped[float] = mapped_column(Float, nullable=False)
    # Per-family proximity signals: {family_code: float [0.0, 1.0]}
    # Populated by precompute_heatmap_accessibility_scores() from FacilityFamily records.
    # NULL on rows created before this column was added (backfilled on next run).
    family_signals: Mapped[dict[str, float] | None] = mapped_column(
        JSON, nullable=True, default=None
    )

    run: Mapped[HeatmapAccessibilityRun] = relationship(
        "HeatmapAccessibilityRun",
        back_populates="scores",
    )
    property_row: Mapped[Property] = relationship("Property", lazy="selectin")

    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "property_id",
            name="uq_heatmap_accessibility_scores_run_property",
        ),
        Index(
            "ix_heatmap_accessibility_scores_run_id",
            "run_id",
        ),
        Index(
            "ix_heatmap_accessibility_scores_property_id",
            "property_id",
        ),
    )
