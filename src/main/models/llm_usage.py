"""LLM API usage audit model for tracking token consumption and estimated cost."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base

if TYPE_CHECKING:
    from main.models.user import User


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class LlmUsage(Base):
    """Audit trail for LLM API calls — tracks tokens, model, cost, and operation."""

    __tablename__ = "llm_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow
    )
    model: Mapped[str] = mapped_column(String, nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    environment: Mapped[str] = mapped_column(String, nullable=False)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_price_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    operation: Mapped[str | None] = mapped_column(String, nullable=True)

    # Relationships
    user: Mapped[User | None] = relationship("User", lazy="selectin")

    __table_args__ = (
        Index("ix_llm_usage_created_at", "created_at"),
        Index("ix_llm_usage_model", "model"),
        Index("ix_llm_usage_user_id", "user_id"),
        Index("ix_llm_usage_environment", "environment"),
    )
