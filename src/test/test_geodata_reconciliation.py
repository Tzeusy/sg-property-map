"""Tests for amenity reconciliation and valid-time versioning."""

from __future__ import annotations

from datetime import date

from main.services.geodata_reconciliation import (
    SourceAmenityRecord,
    SourcePrecedencePolicy,
    build_match_key,
    reconcile_amenity_snapshot,
)


def test_build_match_key_is_deterministic_for_normalized_fields() -> None:
    first = SourceAmenityRecord(
        source_system="OneMap",
        source_reference="A1",
        facility_family="train_station",
        facility_type="train_station",
        name="  RAFFLES   PLACE MRT ",
        lat=1.28310,
        lon=103.85120,
        status="operational",
    )
    second = SourceAmenityRecord(
        source_system="LTA",
        source_reference="B2",
        facility_family="train_station",
        facility_type="train_station",
        name="raffles place mrt",
        lat=1.2831001,
        lon=103.8512002,
        status="operational",
    )

    assert build_match_key(first) == build_match_key(second)


def test_duplicate_source_rows_reconcile_to_one_canonical_with_audit() -> None:
    snapshot_date = date(2026, 2, 1)
    records = [
        SourceAmenityRecord(
            source_system="LTA",
            source_reference="ns26",
            facility_family="train_station",
            facility_type="train_station",
            name="Raffles Place MRT",
            lat=1.2831,
            lon=103.8512,
            status="operational",
            match_key="train|raffles-place",
        ),
        SourceAmenityRecord(
            source_system="LTA",
            source_reference="EW14",
            facility_family="train_station",
            facility_type="train_station",
            name="Raffles Place MRT",
            lat=1.2831,
            lon=103.8512,
            status="operational",
            match_key="train|raffles-place",
        ),
    ]

    state = reconcile_amenity_snapshot(records, as_of=snapshot_date)
    active = state.active_versions(snapshot_date)

    assert len(active) == 1
    assert len(state.source_audits) == 2
    amenity_ids = {audit.amenity_id for audit in state.source_audits}
    assert len(amenity_ids) == 1


def test_government_precedence_wins_and_raw_source_values_are_preserved() -> None:
    snapshot_date = date(2026, 2, 1)
    policy = SourcePrecedencePolicy.government_first(
        authoritative_sources=("lta",),
        source_priority={"lta": 0, "osm": 50},
    )

    state = reconcile_amenity_snapshot(
        [
            SourceAmenityRecord(
                source_system="OSM",
                source_reference="osm-123",
                facility_family="train_station",
                facility_type="train_station",
                name="Raffles Place Station",
                lat=1.2831,
                lon=103.8512,
                status="operational",
                match_key="train|raffles-place",
                raw_values={"raw_name": "Raffles Place Station"},
            ),
            SourceAmenityRecord(
                source_system="LTA",
                source_reference="ns26",
                facility_family="train_station",
                facility_type="train_station",
                name="Raffles Place MRT",
                lat=1.2831,
                lon=103.8512,
                status="operational",
                match_key="train|raffles-place",
                raw_values={"raw_name": "Raffles Place MRT"},
            ),
        ],
        as_of=snapshot_date,
        precedence=policy,
    )

    active = list(state.active_versions(snapshot_date).values())
    assert len(active) == 1
    assert active[0].name == "Raffles Place MRT"

    osm_audit = next(
        audit for audit in state.source_audits if audit.source_system == "osm"
    )
    assert osm_audit.selected_for_canonical is False
    assert osm_audit.raw_values["raw_name"] == "Raffles Place Station"

    lta_audit = next(
        audit for audit in state.source_audits if audit.source_system == "lta"
    )
    assert lta_audit.selected_for_canonical is True


def test_changed_records_roll_effective_windows_forward() -> None:
    state = reconcile_amenity_snapshot(
        [
            SourceAmenityRecord(
                source_system="LTA",
                source_reference="te20",
                facility_family="train_station",
                facility_type="train_station",
                name="Marina Bay MRT",
                lat=1.2760,
                lon=103.8547,
                status="planned",
                match_key="train|marina-bay",
            )
        ],
        as_of=date(2026, 1, 1),
        precedence=SourcePrecedencePolicy.government_first(("lta",)),
    )

    updated = reconcile_amenity_snapshot(
        [
            SourceAmenityRecord(
                source_system="LTA",
                source_reference="te20",
                facility_family="train_station",
                facility_type="train_station",
                name="Marina Bay MRT",
                lat=1.2760,
                lon=103.8547,
                status="operational",
                match_key="train|marina-bay",
            )
        ],
        as_of=date(2026, 6, 1),
        current_state=state,
        precedence=SourcePrecedencePolicy.government_first(("lta",)),
    )

    versions = [
        row for row in updated.versions if row.match_key == "train|marina-bay"
    ]
    assert len(versions) == 2

    old_version = next(row for row in versions if row.status == "planned")
    new_version = next(row for row in versions if row.status == "operational")
    assert old_version.effective_from == date(2026, 1, 1)
    assert old_version.effective_to == date(2026, 6, 1)
    assert new_version.effective_from == date(2026, 6, 1)
    assert new_version.effective_to is None


def test_coordinate_jitter_within_match_precision_does_not_roll_windows() -> None:
    policy = SourcePrecedencePolicy.government_first(("lta",))
    initial_state = reconcile_amenity_snapshot(
        [
            SourceAmenityRecord(
                source_system="LTA",
                source_reference="te20",
                facility_family="train_station",
                facility_type="train_station",
                name="Marina Bay MRT",
                lat=1.2760001,
                lon=103.8547001,
                status="operational",
                match_key="train|marina-bay",
            )
        ],
        as_of=date(2026, 1, 1),
        precedence=policy,
    )

    refreshed_state = reconcile_amenity_snapshot(
        [
            SourceAmenityRecord(
                source_system="LTA",
                source_reference="te20",
                facility_family="train_station",
                facility_type="train_station",
                name="Marina Bay MRT",
                lat=1.2760002,
                lon=103.8547002,
                status="operational",
                match_key="train|marina-bay",
            )
        ],
        as_of=date(2026, 2, 1),
        current_state=initial_state,
        precedence=policy,
    )

    versions = [
        row for row in refreshed_state.versions if row.match_key == "train|marina-bay"
    ]
    assert len(versions) == 1
    assert versions[0].effective_from == date(2026, 1, 1)
    assert versions[0].effective_to is None


def test_removed_authoritative_plans_are_closed_from_active_map() -> None:
    policy = SourcePrecedencePolicy.government_first(("lta",))
    initial_state = reconcile_amenity_snapshot(
        [
            SourceAmenityRecord(
                source_system="LTA",
                source_reference="te21",
                facility_family="train_station",
                facility_type="train_station",
                name="Fictional Future MRT",
                lat=1.3000,
                lon=103.9000,
                status="under_construction",
                match_key="train|future-station",
            )
        ],
        as_of=date(2026, 1, 1),
        precedence=policy,
    )

    # Authoritative source no longer contains the station, but a fallback feed
    # still reports it. State-of-world closure should remove it from active.
    refreshed_state = reconcile_amenity_snapshot(
        [
            SourceAmenityRecord(
                source_system="OSM",
                source_reference="osm-future",
                facility_family="train_station",
                facility_type="train_station",
                name="Fictional Future MRT",
                lat=1.3000,
                lon=103.9000,
                status="under_construction",
                match_key="train|future-station",
            )
        ],
        as_of=date(2026, 4, 1),
        current_state=initial_state,
        precedence=policy,
    )

    assert not refreshed_state.active_versions(date(2026, 4, 1))
    closed_version = next(
        row
        for row in refreshed_state.versions
        if row.match_key == "train|future-station"
    )
    assert closed_version.effective_to == date(2026, 4, 1)
