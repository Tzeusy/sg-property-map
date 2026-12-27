"""Tests for canonical geodata models and constraints."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.ext.asyncio import AsyncSession

from main.models.geodata import (
    Amenity,
    AmenitySourceRef,
    FacilityFamily,
    FacilityType,
    GeoLifecycleStatus,
    RailLine,
    RailStation,
    RailStationLine,
)


async def _facility_type_id(db_session: AsyncSession, code: str) -> int:
    facility_type = await db_session.scalar(
        select(FacilityType).where(FacilityType.code == code)
    )
    assert facility_type is not None
    return facility_type.id


async def test_facility_taxonomy_seeded(db_session: AsyncSession) -> None:
    """Required facility families and types are seeded by migration."""
    families = (
        await db_session.scalars(select(FacilityFamily.code).order_by(FacilityFamily.code))
    ).all()
    facility_types = (
        await db_session.scalars(select(FacilityType.code).order_by(FacilityType.code))
    ).all()

    expected_families = {
        "bus_stop",
        "childcare",
        "hawker_centre",
        "hospital",
        "park",
        "police_station",
        "preschool",
        "school",
        "shopping_mall",
        "sports_facility",
        "supermarket",
        "train_station",
        "train_station_exit",
    }
    expected_types = (expected_families - {"school"}) | {
        "junior_college",
        "mixed_level",
        "primary_school",
        "secondary_school",
    }
    assert set(families) == expected_families
    assert set(facility_types) == expected_types


async def test_amenity_rejects_invalid_status(db_session: AsyncSession) -> None:
    """Amenity status must use the controlled lifecycle enum values."""
    train_station_type_id = await _facility_type_id(db_session, "train_station")
    amenity = Amenity(
        amenity_id="amenity-train-station-invalid",
        name="Invalid Status Station",
        facility_type_id=train_station_type_id,
        lat=1.285,
        lon=103.851,
        status="invalid",
        effective_from=date(2026, 1, 1),
        primary_source_system="LTA",
        primary_source_reference="INVALID-STATION",
    )
    db_session.add(amenity)

    with pytest.raises((IntegrityError, StatementError)):
        await db_session.flush()


async def test_amenity_rejects_invalid_validity_window(db_session: AsyncSession) -> None:
    """effective_to must be strictly greater than effective_from when set."""
    train_station_type_id = await _facility_type_id(db_session, "train_station")
    amenity = Amenity(
        amenity_id="amenity-train-station-bad-window",
        name="Bad Window Station",
        facility_type_id=train_station_type_id,
        lat=1.285,
        lon=103.851,
        status=GeoLifecycleStatus.OPERATIONAL,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 1, 1),
        primary_source_system="LTA",
        primary_source_reference="BAD-WINDOW-STATION",
    )
    db_session.add(amenity)

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_amenity_source_ref_rejects_overlapping_windows(
    db_session: AsyncSession,
) -> None:
    """Same source reference cannot have overlapping validity windows."""
    train_station_type_id = await _facility_type_id(db_session, "train_station")
    amenity = Amenity(
        amenity_id="amenity-train-station-001",
        name="Raffles Place",
        facility_type_id=train_station_type_id,
        lat=1.284,
        lon=103.851,
        status=GeoLifecycleStatus.OPERATIONAL,
        effective_from=date(2026, 1, 1),
        primary_source_system="LTA",
        primary_source_reference="STN-001",
    )
    db_session.add(amenity)
    await db_session.flush()

    db_session.add(
        AmenitySourceRef(
            amenity_id=amenity.id,
            source_system="lta-datamall",
            source_reference="STN-001",
            status=GeoLifecycleStatus.OPERATIONAL,
            effective_from=date(2026, 1, 1),
            effective_to=date(2026, 6, 1),
        )
    )
    await db_session.flush()

    db_session.add(
        AmenitySourceRef(
            amenity_id=amenity.id,
            source_system="lta-datamall",
            source_reference="STN-001",
            status=GeoLifecycleStatus.OPERATIONAL,
            effective_from=date(2026, 5, 1),
            effective_to=date(2026, 9, 1),
        )
    )

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_amenity_source_ref_allows_adjacent_windows(
    db_session: AsyncSession,
) -> None:
    """Adjacent validity windows are allowed for successive source versions."""
    train_station_type_id = await _facility_type_id(db_session, "train_station")
    amenity = Amenity(
        amenity_id="amenity-train-station-002",
        name="City Hall",
        facility_type_id=train_station_type_id,
        lat=1.293,
        lon=103.852,
        status=GeoLifecycleStatus.OPERATIONAL,
        effective_from=date(2026, 1, 1),
        primary_source_system="LTA",
        primary_source_reference="STN-002",
    )
    db_session.add(amenity)
    await db_session.flush()

    db_session.add_all(
        [
            AmenitySourceRef(
                amenity_id=amenity.id,
                source_system="lta-datamall",
                source_reference="STN-002",
                status=GeoLifecycleStatus.OPERATIONAL,
                effective_from=date(2026, 1, 1),
                effective_to=date(2026, 6, 1),
            ),
            AmenitySourceRef(
                amenity_id=amenity.id,
                source_system="lta-datamall",
                source_reference="STN-002",
                status=GeoLifecycleStatus.OPERATIONAL,
                effective_from=date(2026, 6, 1),
                effective_to=None,
            ),
        ]
    )
    await db_session.flush()

    row_count = await db_session.scalar(
        select(func.count())
        .select_from(AmenitySourceRef)
        .where(AmenitySourceRef.source_reference == "STN-002")
    )
    assert row_count == 2


async def test_rail_station_supports_interchange_associations(
    db_session: AsyncSession,
) -> None:
    """A station can be associated with multiple active lines."""
    ns_line = RailLine(
        line_code="NSL",
        name="North South Line",
        status=GeoLifecycleStatus.OPERATIONAL,
        effective_from=date(2026, 1, 1),
    )
    ew_line = RailLine(
        line_code="EWL",
        name="East West Line",
        status=GeoLifecycleStatus.OPERATIONAL,
        effective_from=date(2026, 1, 1),
    )
    station = RailStation(
        station_code="EW13-NS25",
        name="City Hall",
        lat=1.292,
        lon=103.852,
        status=GeoLifecycleStatus.OPERATIONAL,
        effective_from=date(2026, 1, 1),
    )
    db_session.add_all([ns_line, ew_line, station])
    await db_session.flush()

    db_session.add_all(
        [
            RailStationLine(
                rail_station_id=station.id,
                rail_line_id=ns_line.id,
                line_order=25,
                is_interchange=True,
                status=GeoLifecycleStatus.OPERATIONAL,
                effective_from=date(2026, 1, 1),
            ),
            RailStationLine(
                rail_station_id=station.id,
                rail_line_id=ew_line.id,
                line_order=13,
                is_interchange=True,
                status=GeoLifecycleStatus.OPERATIONAL,
                effective_from=date(2026, 1, 1),
            ),
        ]
    )
    await db_session.flush()

    linked_lines = (
        await db_session.scalars(
            select(RailStationLine.rail_line_id).where(
                RailStationLine.rail_station_id == station.id
            )
        )
    ).all()
    assert sorted(linked_lines) == sorted([ns_line.id, ew_line.id])
