from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from main.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from main.models.requirement_listing import RequirementListing
    from main.models.run import Run
    from main.models.user import User


class Requirement(TimestampMixin, Base):
    __tablename__ = "requirements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
    )
    label: Mapped[str] = mapped_column(String, nullable=False)
    property_type: Mapped[str] = mapped_column(String, nullable=False)
    listing_type: Mapped[str | None] = mapped_column(String, nullable=True, default="rent")
    target_areas: Mapped[list | None] = mapped_column(JSON, nullable=True)
    budget_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    budget_currency: Mapped[str] = mapped_column(String, nullable=False, default="SGD")
    bedrooms_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    study_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    priority_criteria: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    schedule_cron: Mapped[str | None] = mapped_column(String, nullable=True)
    alerts_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    alert_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Relationships
    user: Mapped[User] = relationship("User", back_populates="requirements")
    runs: Mapped[list[Run]] = relationship(
        "Run", back_populates="requirement", lazy="selectin"
    )
    requirement_listings: Mapped[list[RequirementListing]] = relationship(
        "RequirementListing", back_populates="requirement", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_requirements_user_id_is_active", "user_id", "is_active"),
    )
