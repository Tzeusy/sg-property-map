from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from main.models.property import Property


class PropertyAlias(Base, TimestampMixin):
    __tablename__ = "property_aliases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    property_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("properties.id"), nullable=False, index=True
    )
    alias: Mapped[str] = mapped_column(String, nullable=False)
    normalized_alias_key: Mapped[str] = mapped_column(
        String, nullable=False, unique=True
    )
    source_system: Mapped[str] = mapped_column(String, nullable=False)

    property_row: Mapped[Property] = relationship(
        "Property", back_populates="aliases", lazy="selectin"
    )
