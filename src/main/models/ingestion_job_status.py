from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from main.models.base import Base, TimestampMixin


class IngestionJobStatus(Base, TimestampMixin):
    """Latest known run status for one static ingestion job."""

    __tablename__ = "ingestion_job_statuses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_key: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    display_label: Mapped[str] = mapped_column(String, nullable=False)
    last_status: Mapped[str] = mapped_column(String, nullable=False, default="never")
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
