from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from main.models.base import Base, TimestampMixin


class GeodataStatus(Base, TimestampMixin):
    """Per-family geodata ingestion freshness and alert state."""

    __tablename__ = "geodata_statuses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    family: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    cadence_bucket: Mapped[str] = mapped_column(String, nullable=False)
    source_name: Mapped[str] = mapped_column(String, nullable=False)
    dataset_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    freshness_state: Mapped[str] = mapped_column(String, nullable=False, default="degraded")
    schema_fingerprint: Mapped[str | None] = mapped_column(String, nullable=True)
    active_alerts: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
