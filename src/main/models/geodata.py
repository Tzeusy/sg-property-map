from __future__ import annotations

from datetime import date
from enum import StrEnum

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base, TimestampMixin


class RoadClassEnum(StrEnum):
    EXPRESSWAY = "expressway"
    MAJOR_ROAD = "major_road"


_road_class_enum = Enum(
    RoadClassEnum,
    values_callable=lambda classes: [c.value for c in classes],
    native_enum=False,
    create_constraint=False,
    validate_strings=True,
)


class GeoLifecycleStatus(StrEnum):
    OPERATIONAL = "operational"
    UNDER_CONSTRUCTION = "under_construction"
    PLANNED = "planned"
    CLOSED = "closed"


_geo_lifecycle_status_enum = Enum(
    GeoLifecycleStatus,
    values_callable=lambda statuses: [status.value for status in statuses],
    native_enum=False,
    create_constraint=False,
    validate_strings=True,
)


class FacilityFamily(TimestampMixin, Base):
    __tablename__ = "facility_families"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(String, nullable=True)

    facility_types: Mapped[list[FacilityType]] = relationship(
        "FacilityType", back_populates="facility_family", lazy="selectin"
    )


class FacilityType(TimestampMixin, Base):
    __tablename__ = "facility_types"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_family_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("facility_families.id"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(String, nullable=True)

    facility_family: Mapped[FacilityFamily] = relationship(
        "FacilityFamily", back_populates="facility_types"
    )
    amenities: Mapped[list[Amenity]] = relationship(
        "Amenity", back_populates="facility_type", lazy="selectin"
    )

    __table_args__ = (Index("ix_facility_types_family_id", "facility_family_id"),)


class Amenity(TimestampMixin, Base):
    __tablename__ = "amenities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    amenity_id: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    facility_type_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("facility_types.id"),
        nullable=False,
    )
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[GeoLifecycleStatus] = mapped_column(
        _geo_lifecycle_status_enum,
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    primary_source_system: Mapped[str] = mapped_column(String, nullable=False)
    primary_source_reference: Mapped[str] = mapped_column(String, nullable=False)

    facility_type: Mapped[FacilityType] = relationship(
        "FacilityType", back_populates="amenities"
    )
    source_refs: Mapped[list[AmenitySourceRef]] = relationship(
        "AmenitySourceRef", back_populates="amenity", lazy="selectin"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('operational', 'under_construction', 'planned', 'closed')",
            name="ck_amenities_status",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_amenities_valid_window",
        ),
        Index(
            "ix_amenities_bbox_asof",
            "lat",
            "lon",
            "status",
            "effective_from",
            "effective_to",
        ),
        Index(
            "ix_amenities_type_bbox_asof",
            "facility_type_id",
            "lat",
            "lon",
            "status",
            "effective_from",
            "effective_to",
        ),
    )


class AmenitySourceRef(TimestampMixin, Base):
    __tablename__ = "amenity_source_refs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    amenity_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("amenities.id"),
        nullable=False,
    )
    source_system: Mapped[str] = mapped_column(String, nullable=False)
    source_reference: Mapped[str] = mapped_column(String, nullable=False)
    source_payload: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    observed_name: Mapped[str | None] = mapped_column(String, nullable=True)
    observed_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    observed_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[GeoLifecycleStatus] = mapped_column(
        _geo_lifecycle_status_enum,
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    amenity: Mapped[Amenity] = relationship("Amenity", back_populates="source_refs")

    __table_args__ = (
        UniqueConstraint(
            "source_system",
            "source_reference",
            "effective_from",
            name="uq_amenity_src_ref_version",
        ),
        CheckConstraint(
            "status IN ('operational', 'under_construction', 'planned', 'closed')",
            name="ck_amenity_src_refs_status",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_amenity_src_refs_valid_window",
        ),
        Index(
            "ix_amenity_src_ref_lookup",
            "source_system",
            "source_reference",
        ),
        Index(
            "ix_amenity_src_ref_asof",
            "source_system",
            "source_reference",
            "status",
            "effective_from",
            "effective_to",
        ),
    )


class RailLine(TimestampMixin, Base):
    __tablename__ = "rail_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_code: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    color_hex: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[GeoLifecycleStatus] = mapped_column(
        _geo_lifecycle_status_enum,
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    segments: Mapped[list[RailLineSegment]] = relationship(
        "RailLineSegment", back_populates="rail_line", lazy="selectin"
    )
    station_links: Mapped[list[RailStationLine]] = relationship(
        "RailStationLine", back_populates="rail_line", lazy="selectin"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('operational', 'under_construction', 'planned', 'closed')",
            name="ck_rail_lines_status",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_rail_lines_valid_window",
        ),
        Index(
            "ix_rail_lines_asof",
            "status",
            "effective_from",
            "effective_to",
        ),
    )


class RailLineSegment(TimestampMixin, Base):
    __tablename__ = "rail_line_segments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rail_line_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("rail_lines.id"),
        nullable=False,
    )
    segment_order: Mapped[int] = mapped_column(Integer, nullable=False)
    min_lat: Mapped[float] = mapped_column(Float, nullable=False)
    max_lat: Mapped[float] = mapped_column(Float, nullable=False)
    min_lon: Mapped[float] = mapped_column(Float, nullable=False)
    max_lon: Mapped[float] = mapped_column(Float, nullable=False)
    start_lat: Mapped[float] = mapped_column(Float, nullable=False)
    start_lon: Mapped[float] = mapped_column(Float, nullable=False)
    end_lat: Mapped[float] = mapped_column(Float, nullable=False)
    end_lon: Mapped[float] = mapped_column(Float, nullable=False)
    path_json: Mapped[list[list[float]] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[GeoLifecycleStatus] = mapped_column(
        _geo_lifecycle_status_enum,
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    rail_line: Mapped[RailLine] = relationship("RailLine", back_populates="segments")

    __table_args__ = (
        UniqueConstraint(
            "rail_line_id",
            "segment_order",
            "effective_from",
            name="uq_rail_segments_line_order_from",
        ),
        CheckConstraint(
            "status IN ('operational', 'under_construction', 'planned', 'closed')",
            name="ck_rail_segments_status",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_rail_segments_valid_window",
        ),
        CheckConstraint("min_lat <= max_lat", name="ck_rail_segments_min_lat"),
        CheckConstraint("min_lon <= max_lon", name="ck_rail_segments_min_lon"),
        Index(
            "ix_rail_segments_bbox_asof",
            "min_lat",
            "max_lat",
            "min_lon",
            "max_lon",
            "status",
            "effective_from",
            "effective_to",
        ),
        Index(
            "ix_rail_segments_line_asof",
            "rail_line_id",
            "status",
            "effective_from",
            "effective_to",
        ),
    )


class RailStation(TimestampMixin, Base):
    __tablename__ = "rail_stations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    station_code: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[GeoLifecycleStatus] = mapped_column(
        _geo_lifecycle_status_enum,
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    line_links: Mapped[list[RailStationLine]] = relationship(
        "RailStationLine", back_populates="rail_station", lazy="selectin"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('operational', 'under_construction', 'planned', 'closed')",
            name="ck_rail_stations_status",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_rail_stations_valid_window",
        ),
        Index(
            "ix_rail_stations_bbox_asof",
            "lat",
            "lon",
            "status",
            "effective_from",
            "effective_to",
        ),
    )


class RailStationLine(TimestampMixin, Base):
    __tablename__ = "rail_station_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rail_station_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("rail_stations.id"),
        nullable=False,
    )
    rail_line_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("rail_lines.id"),
        nullable=False,
    )
    line_order: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_interchange: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[GeoLifecycleStatus] = mapped_column(
        _geo_lifecycle_status_enum,
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    rail_station: Mapped[RailStation] = relationship(
        "RailStation", back_populates="line_links"
    )
    rail_line: Mapped[RailLine] = relationship("RailLine", back_populates="station_links")

    __table_args__ = (
        UniqueConstraint(
            "rail_station_id",
            "rail_line_id",
            "effective_from",
            name="uq_station_lines_station_line_from",
        ),
        CheckConstraint(
            "status IN ('operational', 'under_construction', 'planned', 'closed')",
            name="ck_station_lines_status",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_station_lines_valid_window",
        ),
        Index(
            "ix_station_lines_station_asof",
            "rail_station_id",
            "status",
            "effective_from",
            "effective_to",
        ),
        Index(
            "ix_station_lines_line_asof",
            "rail_line_id",
            "status",
            "effective_from",
            "effective_to",
        ),
    )


class RoadLine(TimestampMixin, Base):
    __tablename__ = "road_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    road_code: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    road_class: Mapped[RoadClassEnum] = mapped_column(_road_class_enum, nullable=False)
    color_hex: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[GeoLifecycleStatus] = mapped_column(
        _geo_lifecycle_status_enum,
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    segments: Mapped[list[RoadLineSegment]] = relationship(
        "RoadLineSegment", back_populates="road_line", lazy="selectin"
    )

    __table_args__ = (
        CheckConstraint(
            "road_class IN ('expressway', 'major_road')",
            name="ck_road_lines_road_class",
        ),
        CheckConstraint(
            "status IN ('operational', 'under_construction', 'planned', 'closed')",
            name="ck_road_lines_status",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_road_lines_valid_window",
        ),
        Index(
            "ix_road_lines_class_asof",
            "road_class",
            "status",
            "effective_from",
            "effective_to",
        ),
    )


class RoadLineSegment(TimestampMixin, Base):
    __tablename__ = "road_line_segments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    road_line_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("road_lines.id"),
        nullable=False,
    )
    segment_order: Mapped[int] = mapped_column(Integer, nullable=False)
    min_lat: Mapped[float] = mapped_column(Float, nullable=False)
    max_lat: Mapped[float] = mapped_column(Float, nullable=False)
    min_lon: Mapped[float] = mapped_column(Float, nullable=False)
    max_lon: Mapped[float] = mapped_column(Float, nullable=False)
    start_lat: Mapped[float] = mapped_column(Float, nullable=False)
    start_lon: Mapped[float] = mapped_column(Float, nullable=False)
    end_lat: Mapped[float] = mapped_column(Float, nullable=False)
    end_lon: Mapped[float] = mapped_column(Float, nullable=False)
    path_json: Mapped[list[list[float]] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[GeoLifecycleStatus] = mapped_column(
        _geo_lifecycle_status_enum,
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    road_line: Mapped[RoadLine] = relationship("RoadLine", back_populates="segments")

    __table_args__ = (
        UniqueConstraint(
            "road_line_id",
            "segment_order",
            "effective_from",
            name="uq_road_segments_line_order_from",
        ),
        CheckConstraint(
            "status IN ('operational', 'under_construction', 'planned', 'closed')",
            name="ck_road_segments_status",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_road_segments_valid_window",
        ),
        CheckConstraint("min_lat <= max_lat", name="ck_road_segments_min_lat"),
        CheckConstraint("min_lon <= max_lon", name="ck_road_segments_min_lon"),
        Index(
            "ix_road_segments_bbox_asof",
            "min_lat",
            "max_lat",
            "min_lon",
            "max_lon",
            "status",
            "effective_from",
            "effective_to",
        ),
        Index(
            "ix_road_segments_line_asof",
            "road_line_id",
            "status",
            "effective_from",
            "effective_to",
        ),
    )
