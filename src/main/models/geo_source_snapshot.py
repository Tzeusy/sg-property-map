from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from main.models.base import Base, TimestampMixin


class GeoSourceSnapshot(Base, TimestampMixin):
    """Persisted source snapshots for geodata baseline and refresh runs."""

    __tablename__ = "geo_source_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_key: Mapped[str] = mapped_column(String, nullable=False)
    source_name: Mapped[str] = mapped_column(String, nullable=False)
    adapter_name: Mapped[str] = mapped_column(String, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String, nullable=False)

    status: Mapped[str] = mapped_column(String, nullable=False)
    schema_fingerprint: Mapped[str] = mapped_column(String, nullable=False)
    payload_fingerprint: Mapped[str] = mapped_column(String, nullable=False)
    schema_fields: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    required_fields: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)

    record_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    normalized_payload: Mapped[dict[str, Any] | list[dict[str, Any]] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    fetched_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    schema_changed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    previous_schema_fingerprint: Mapped[str | None] = mapped_column(String, nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String, nullable=True)

    __table_args__ = (
        Index(
            "ix_geo_source_snapshots_dataset_source_status",
            "dataset_key",
            "source_name",
            "status",
        ),
        Index("ix_geo_source_snapshots_published_at", "published_at"),
        Index(
            "ix_geo_source_snapshots_dataset_source_payload",
            "dataset_key",
            "source_name",
            "payload_fingerprint",
        ),
    )
