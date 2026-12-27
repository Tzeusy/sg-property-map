"""Report ORM model for persisting generated daily summaries."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from main.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from main.models.requirement import Requirement


class Report(TimestampMixin, Base):
    """Persisted daily summary report for a single requirement.

    Each pipeline run that reaches the reporter stage creates one Report
    per requirement, capturing the generated summary text, deal count,
    and the top deals payload for downstream rendering or auditing.
    """

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    requirement_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("requirements.id"),
        nullable=False,
    )
    summary_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    deal_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    top_deals_json: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # Optional pipeline correlation identifier (UUIDv7 from the pipeline root span).
    pipeline_run_id: Mapped[str | None] = mapped_column(String, nullable=True)

    # Relationships
    requirement: Mapped[Requirement] = relationship("Requirement", lazy="selectin")
