"""Notification ORM model for persisting delivery status of pipeline notifications."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from main.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from main.models.requirement import Requirement


class Notification(TimestampMixin, Base):
    """Persisted delivery record for a pipeline notification.

    Created for each notification attempt (summary or alert) made by the
    Notifier Agent.  The ``status`` field tracks whether the message was
    successfully delivered, and ``error`` captures any delivery failure
    message for debugging.

    Channels match the delivery mechanisms used by the Notifier Agent:
    - ``"telegram"`` — sent via python-telegram-bot
    - ``"email"``    — reserved for future use
    - ``"webhook"``  — reserved for future use
    """

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    requirement_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("requirements.id"),
        nullable=True,
    )
    channel: Mapped[str] = mapped_column(String, nullable=False)
    payload_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # "pending" | "sent" | "failed"
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Optional pipeline correlation identifier (UUIDv7 from the pipeline root span).
    pipeline_run_id: Mapped[str | None] = mapped_column(String, nullable=True)

    # Relationships
    requirement: Mapped[Requirement | None] = relationship(
        "Requirement", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_notifications_requirement_id", "requirement_id"),
        Index("ix_notifications_channel", "channel"),
        Index("ix_notifications_status", "status"),
    )
