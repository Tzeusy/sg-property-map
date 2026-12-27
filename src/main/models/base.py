from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, event
from sqlalchemy.engine import Connection
from sqlalchemy.orm import DeclarativeBase, Mapped, Mapper, mapped_column


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    """Base class for all ORM models."""

    pass


class TimestampMixin:
    """Mixin that adds created_at and updated_at columns to any model."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=_utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=_utcnow,
        onupdate=_utcnow,
        nullable=False,
    )


def _coerce_datetime_fields_to_naive_utc(target: object) -> None:
    """Normalize timezone-aware datetimes to naive UTC for DateTime columns."""
    mapper: Mapper[Any] = target.__mapper__  # type: ignore[attr-defined]
    for column in mapper.columns:
        if not isinstance(column.type, DateTime) or column.type.timezone:
            continue
        value = getattr(target, column.key, None)
        if not isinstance(value, datetime):
            continue
        if value.tzinfo is None:
            continue
        setattr(target, column.key, value.astimezone(UTC).replace(tzinfo=None))


@event.listens_for(Base, "before_insert", propagate=True)
def _normalize_insert_datetimes(
    _mapper: Mapper[Any],
    _connection: Connection,
    target: object,
) -> None:
    _coerce_datetime_fields_to_naive_utc(target)


@event.listens_for(Base, "before_update", propagate=True)
def _normalize_update_datetimes(
    _mapper: Mapper[Any],
    _connection: Connection,
    target: object,
) -> None:
    _coerce_datetime_fields_to_naive_utc(target)
