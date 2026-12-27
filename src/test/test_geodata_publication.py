"""Tests for canonical geodata publication from source snapshots."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import main.geodata.baseline_ingestion as baseline_module
from main.geodata.baseline_ingestion import run_baseline_ingestion
from main.geodata.publication import (
    _load_reconciliation_state_from_db,
    publish_canonical_geodata,
)
from main.models.geo_source_snapshot import GeoSourceSnapshot
from main.models.geodata import (
    Amenity,
    AmenitySourceRef,
    FacilityType,
    GeoLifecycleStatus,
    RailLine,
    RailLineSegment,
    RailStation,
    RailStationLine,
)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_GEODATA_CONFIG = _PROJECT_ROOT / "config" / "geodata_sources.yaml"


async def test_publish_canonical_geodata_populates_amenities_and_transit(
    db_session: AsyncSession,
) -> None:
    ingestion = await run_baseline_ingestion(db_session, api_key="")
    assert ingestion.failed == 0

    summary = await publish_canonical_geodata(
        db_session,
        as_of=date(2026, 2, 24),
    )
    assert summary.failed == 0
    assert summary.published == 14
    assert summary.skipped == 2  # bus_route and bus_service are relational (snapshot-only)

    amenity_count = await db_session.scalar(select(func.count()).select_from(Amenity))
    amenity_source_ref_count = await db_session.scalar(
        select(func.count()).select_from(AmenitySourceRef)
    )
    # train_stations shapefile (231 polygons) is enriched to per-code records:
    # 204 unique stn_nam_de entries → ~215 matched codes + ~20 unmatched depots/facilities
    # → ~235 pre-adapter rows → ~232 canonical train station amenities (after dedup).
    # train_station_exit shapefile has 595 raw records; the adapter deduplicates
    # 9 duplicate stn_name|exit_code pairs to yield 586 canonical exits.
    # Add 8 records from the other 4 fixture datasets (2 each).
    # Total canonical amenities: ~232 train + 586 exits + 8 others = ~826.
    assert amenity_count >= 775
    # source_refs = one per canonical amenity
    assert amenity_source_ref_count >= 775

    line_count = await db_session.scalar(select(func.count()).select_from(RailLine))
    station_count = await db_session.scalar(select(func.count()).select_from(RailStation))
    segment_count = await db_session.scalar(select(func.count()).select_from(RailLineSegment))
    station_line_count = await db_session.scalar(
        select(func.count()).select_from(RailStationLine)
    )
    # Full topology: 11 lines, 216 stations, 213 segments, 218 station_line memberships
    assert line_count == 11
    assert station_count == 216
    assert segment_count == 213
    assert station_line_count == 218


async def test_publish_canonical_geodata_is_idempotent(
    db_session: AsyncSession,
) -> None:
    await run_baseline_ingestion(db_session, api_key="")
    first = await publish_canonical_geodata(
        db_session,
        as_of=date(2026, 2, 24),
    )
    second = await publish_canonical_geodata(
        db_session,
        as_of=date(2026, 2, 24),
    )

    assert first.published == 14
    assert first.skipped == 2  # bus_route and bus_service are always skipped
    assert second.published == 0
    assert second.skipped == 16
    assert second.failed == 0

    amenity_count = await db_session.scalar(select(func.count()).select_from(Amenity))
    line_count = await db_session.scalar(select(func.count()).select_from(RailLine))
    segment_count = await db_session.scalar(select(func.count()).select_from(RailLineSegment))
    assert amenity_count >= 775
    # Full topology: 11 lines, 213 segments
    assert line_count == 11
    assert segment_count == 213


async def test_supermarket_publication_keeps_stable_source_references(
    db_session: AsyncSession,
    monkeypatch,
) -> None:
    rows = [
        {
            "name": "NTUC FairPrice",
            "description": "BLK 1 TANJONG PAGAR PLAZA #01-01",
            "lat": 1.2768,
            "lon": 103.8432,
        },
        {
            "name": "Sheng Siong",
            "description": "5 TELOK BLANGAH CRESCENT #01-01",
            "lat": 1.2730,
            "lon": 103.8206,
        },
    ]

    async def _fake_load_with_retry(
        source,
        *,
        api_key: str = "",
        session: Any | None = None,
        load_report: Any | None = None,
    ) -> Any:
        assert source.source_name == "openstreetmap_supermarkets"
        assert api_key == ""
        assert session is db_session
        assert load_report is not None
        return rows

    monkeypatch.setattr(
        baseline_module,
        "_load_source_payload_with_retry",
        _fake_load_with_retry,
    )

    first_ingestion = await run_baseline_ingestion(
        db_session,
        dataset_keys=["supermarket"],
        api_key="test-key",
    )
    assert first_ingestion.failed == 0
    assert first_ingestion.published == 1

    first_publish = await publish_canonical_geodata(
        db_session,
        dataset_keys=["supermarket"],
        as_of=date(2026, 2, 24),
    )
    assert first_publish.failed == 0
    assert first_publish.published == 1

    supermarket_type_id = (
        await db_session.execute(
            select(FacilityType.id).where(FacilityType.code == "supermarket")
        )
    ).scalar_one()

    refs_v1 = (
        await db_session.execute(
            select(Amenity.primary_source_reference)
            .where(Amenity.facility_type_id == supermarket_type_id)
            .where(Amenity.effective_to.is_(None))
            .order_by(Amenity.primary_source_reference.asc())
        )
    ).scalars().all()
    expected_refs = sorted(row["description"] for row in rows)
    assert refs_v1 == expected_refs

    second_ingestion = await run_baseline_ingestion(
        db_session,
        dataset_keys=["supermarket"],
        api_key="test-key",
    )
    assert second_ingestion.failed == 0

    second_publish = await publish_canonical_geodata(
        db_session,
        dataset_keys=["supermarket"],
        as_of=date(2026, 2, 25),
    )
    assert second_publish.failed == 0

    refs_v2 = (
        await db_session.execute(
            select(Amenity.primary_source_reference)
            .where(Amenity.facility_type_id == supermarket_type_id)
            .where(Amenity.effective_to.is_(None))
            .order_by(Amenity.primary_source_reference.asc())
        )
    ).scalars().all()
    assert refs_v2 == expected_refs


async def test_police_station_publication_rows_are_map_ready_with_provenance(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    config_path = _rewrite_dataset_path(
        tmp_path=tmp_path,
        dataset_key="police_station",
        path=_PROJECT_ROOT / "config" / "geodata_baselines" / "police_stations.json",
    )
    await run_baseline_ingestion(
        db_session,
        dataset_keys=["police_station"],
        config_path=config_path,
        api_key="",
    )
    publication = await publish_canonical_geodata(
        db_session,
        dataset_keys=["police_station"],
        as_of=date(2026, 3, 17),
        config_path=config_path,
    )
    assert publication.failed == 0
    assert publication.published == 1

    police_type_id = (
        await db_session.execute(
            select(FacilityType.id).where(FacilityType.code == "police_station")
        )
    ).scalar_one()

    amenity = (
        await db_session.execute(
            select(Amenity).where(
                Amenity.facility_type_id == police_type_id,
                Amenity.effective_to.is_(None),
            )
        )
    ).scalar_one()
    assert amenity.lat is not None
    assert amenity.lon is not None
    assert amenity.primary_source_system == "data_gov_sg_police_stations"
    assert amenity.primary_source_reference == "PS-001"

    source_ref = (
        await db_session.execute(
            select(AmenitySourceRef).where(
                AmenitySourceRef.amenity_id == amenity.id,
                AmenitySourceRef.effective_to.is_(None),
            )
        )
    ).scalar_one()
    assert source_ref.observed_lat == amenity.lat
    assert source_ref.observed_lon == amenity.lon
    assert source_ref.source_system == "data_gov_sg_police_stations"
    assert source_ref.source_reference == "PS-001"


async def test_publish_community_dataset_skips_unresolved_rows_without_coordinates(
    db_session: AsyncSession,
) -> None:
    db_session.add(
        GeoSourceSnapshot(
            dataset_key="school",
            source_name="data_gov_sg_moe_schools",
            adapter_name="school",
            extraction_method="data_gov_sg_api",
            status="published",
            schema_fingerprint="school-schema-v1",
            payload_fingerprint="school-payload-v1",
            schema_fields={"records": ["external_id", "name", "lat", "lon"]},
            required_fields={"records": ["external_id", "name", "lat", "lon"]},
            record_count=2,
            normalized_payload=[
                {
                    "external_id": "SCH-001",
                    "name": "Resolved School",
                    "lat": 1.3201,
                    "lon": 103.8112,
                    "lifecycle_state": "operational",
                },
                {
                    "external_id": "SCH-002",
                    "name": "Unresolved School",
                    "lifecycle_state": "operational",
                },
            ],
            fetched_at=datetime(2026, 3, 17, tzinfo=UTC).replace(tzinfo=None),
            published_at=datetime(2026, 3, 17, tzinfo=UTC).replace(tzinfo=None),
            schema_changed=False,
        )
    )
    await db_session.flush()

    publication = await publish_canonical_geodata(
        db_session,
        dataset_keys=["school"],
        as_of=date(2026, 3, 17),
    )
    assert publication.failed == 0
    assert publication.published == 1

    school_type_id = (
        await db_session.execute(select(FacilityType.id).where(FacilityType.code == "mixed_level"))
    ).scalar_one()
    rows = list(
        (
            await db_session.execute(
                select(Amenity).where(
                    Amenity.facility_type_id == school_type_id,
                    Amenity.effective_to.is_(None),
                )
            )
        ).scalars()
    )
    assert len(rows) == 1
    assert rows[0].primary_source_reference == "SCH-001"
    assert rows[0].lat == 1.3201
    assert rows[0].lon == 103.8112


async def test_shopping_mall_source_references_remain_stable_across_runs(
    db_session: AsyncSession,
) -> None:
    """Shopping-mall publication preserves stable source_reference identities."""
    await run_baseline_ingestion(
        db_session,
        dataset_keys=["shopping_mall"],
        api_key="",
    )
    first = await publish_canonical_geodata(
        db_session,
        dataset_keys=["shopping_mall"],
        as_of=date(2026, 2, 24),
    )
    assert first.failed == 0
    assert first.published == 1

    first_refs = list(
        (
            await db_session.execute(
                select(AmenitySourceRef.source_reference)
                .join(Amenity, Amenity.id == AmenitySourceRef.amenity_id)
                .join(FacilityType, FacilityType.id == Amenity.facility_type_id)
                .where(
                    FacilityType.code == "shopping_mall",
                    AmenitySourceRef.effective_to.is_(None),
                )
                .order_by(AmenitySourceRef.source_reference.asc())
            )
        ).scalars()
    )
    assert first_refs

    await run_baseline_ingestion(
        db_session,
        dataset_keys=["shopping_mall"],
        api_key="",
    )
    second = await publish_canonical_geodata(
        db_session,
        dataset_keys=["shopping_mall"],
        as_of=date(2026, 2, 25),
    )
    assert second.failed == 0

    second_refs = list(
        (
            await db_session.execute(
                select(AmenitySourceRef.source_reference)
                .join(Amenity, Amenity.id == AmenitySourceRef.amenity_id)
                .join(FacilityType, FacilityType.id == Amenity.facility_type_id)
                .where(
                    FacilityType.code == "shopping_mall",
                    AmenitySourceRef.effective_to.is_(None),
                )
                .order_by(AmenitySourceRef.source_reference.asc())
            )
        ).scalars()
    )
    assert second_refs == first_refs


async def test_publish_closes_removed_amenity_records(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    await run_baseline_ingestion(db_session, api_key="")
    await publish_canonical_geodata(
        db_session,
        as_of=date(2026, 2, 24),
    )

    # "EW11" (Lavender MRT Station) is a single-code station — after station code
    # enrichment it produces exactly one record with external_id == "EW11".
    # Use it to test amenity closure when the code is removed from the fixture.
    target_code = "EW11"
    lavender_before = (
        await db_session.execute(
            select(Amenity).where(Amenity.primary_source_reference == target_code)
        )
    ).scalar_one()
    assert lavender_before.effective_to is None

    trimmed_payload = json.loads(
        (_PROJECT_ROOT / "config" / "geodata_baselines" / "train_stations.json").read_text()
    )
    # The fixture is now one record per stn_code — remove the EW11 record.
    trimmed_payload = [row for row in trimmed_payload if row.get("stn_code") != target_code]
    trimmed_path = tmp_path / "train_stations_trimmed.json"
    trimmed_path.write_text(json.dumps(trimmed_payload))

    config_path = _rewrite_dataset_path(
        tmp_path=tmp_path,
        dataset_key="train_station",
        path=trimmed_path,
    )

    await run_baseline_ingestion(
        db_session,
        dataset_keys=["train_station"],
        config_path=config_path,
        api_key="",
    )
    publication = await publish_canonical_geodata(
        db_session,
        dataset_keys=["train_station"],
        as_of=date(2026, 2, 25),
        config_path=config_path,
    )
    assert publication.failed == 0

    lavender_after = (
        await db_session.execute(
            select(Amenity).where(Amenity.primary_source_reference == target_code)
        )
    ).scalar_one()
    assert lavender_after.effective_to == date(2026, 2, 25)


async def test_publish_same_day_removal_does_not_violate_effective_window(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    """Removing an amenity within the same as_of day should remain valid."""
    as_of = date(2026, 2, 24)
    await run_baseline_ingestion(db_session, api_key="")
    await publish_canonical_geodata(
        db_session,
        as_of=as_of,
    )

    target_code = "EW11"
    existing = (
        await db_session.execute(
            select(Amenity).where(Amenity.primary_source_reference == target_code)
        )
    ).scalar_one()
    assert existing.effective_from == as_of
    assert existing.status == GeoLifecycleStatus.OPERATIONAL
    assert existing.effective_to is None

    trimmed_payload = json.loads(
        (_PROJECT_ROOT / "config" / "geodata_baselines" / "train_stations.json").read_text()
    )
    trimmed_payload = [row for row in trimmed_payload if row.get("stn_code") != target_code]
    trimmed_path = tmp_path / "train_stations_trimmed_same_day.json"
    trimmed_path.write_text(json.dumps(trimmed_payload))
    config_path = _rewrite_dataset_path(
        tmp_path=tmp_path,
        dataset_key="train_station",
        path=trimmed_path,
    )

    await run_baseline_ingestion(
        db_session,
        dataset_keys=["train_station"],
        config_path=config_path,
        api_key="",
    )
    same_day_publish = await publish_canonical_geodata(
        db_session,
        dataset_keys=["train_station"],
        as_of=as_of,
        config_path=config_path,
    )
    assert same_day_publish.failed == 0

    removed = (
        await db_session.execute(
            select(Amenity).where(Amenity.primary_source_reference == target_code)
        )
    ).scalar_one()
    assert removed.effective_from == as_of
    assert removed.effective_to is None
    assert removed.status == GeoLifecycleStatus.CLOSED


async def test_publish_versions_transit_segments_when_geometry_changes(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    await run_baseline_ingestion(db_session, api_key="")
    await publish_canonical_geodata(
        db_session,
        dataset_keys=["transit_topology"],
        as_of=date(2026, 2, 24),
    )

    payload = json.loads(
        (_PROJECT_ROOT / "config" / "geodata_baselines" / "transit_topology.json").read_text()
    )
    payload["segments"][0]["path"] = [[103.8506, 1.2819], [103.8548, 1.2763]]
    changed_path = tmp_path / "transit_topology_changed.json"
    changed_path.write_text(json.dumps(payload))

    config_path = _rewrite_dataset_path(
        tmp_path=tmp_path,
        dataset_key="transit_topology",
        path=changed_path,
    )
    await run_baseline_ingestion(
        db_session,
        dataset_keys=["transit_topology"],
        config_path=config_path,
        api_key="",
    )
    await publish_canonical_geodata(
        db_session,
        dataset_keys=["transit_topology"],
        as_of=date(2026, 2, 25),
        config_path=config_path,
    )

    rows = (
        await db_session.execute(
            select(RailLineSegment)
            .join(RailLine, RailLine.id == RailLineSegment.rail_line_id)
            .where(
                RailLine.line_code == "NSL",
                RailLineSegment.segment_order == 1,
            )
            .order_by(RailLineSegment.effective_from.asc())
        )
    ).scalars().all()

    assert len(rows) == 2
    assert rows[0].effective_to == date(2026, 2, 25)
    assert rows[1].effective_from == date(2026, 2, 25)
    assert rows[1].effective_to is None


async def test_load_reconciliation_state_from_db_returns_empty_before_any_publish(
    db_session: AsyncSession,
) -> None:
    """State loaded before any publication run should be empty."""
    state = await _load_reconciliation_state_from_db(
        db_session,
        dataset_key="train_station",
        as_of=date(2026, 2, 24),
    )
    assert state.versions == []
    assert state.source_audits == []


async def test_load_reconciliation_state_from_db_returns_empty_for_unknown_dataset(
    db_session: AsyncSession,
) -> None:
    """Unknown dataset key (no facility_type row) returns empty state."""
    state = await _load_reconciliation_state_from_db(
        db_session,
        dataset_key="nonexistent_dataset",
        as_of=date(2026, 2, 24),
    )
    assert state.versions == []
    assert state.source_audits == []


async def test_load_reconciliation_state_from_db_populates_versions_and_audits(
    db_session: AsyncSession,
) -> None:
    """After a first publication, DB state should be loadable and have versions+audits."""
    await run_baseline_ingestion(db_session, api_key="")
    await publish_canonical_geodata(
        db_session,
        dataset_keys=["train_station"],
        as_of=date(2026, 2, 24),
    )
    await db_session.flush()

    state = await _load_reconciliation_state_from_db(
        db_session,
        dataset_key="train_station",
        as_of=date(2026, 2, 25),
    )

    # The state should have versions for all published amenities.
    assert len(state.versions) > 0
    # All versions loaded must have effective_from < 2026-02-25 (as_of).
    for version in state.versions:
        assert version.effective_from < date(2026, 2, 25)
    # Source audits should be populated from amenity_source_refs.
    assert len(state.source_audits) > 0


async def test_load_reconciliation_state_excludes_same_day_rows(
    db_session: AsyncSession,
) -> None:
    """Rows with effective_from == as_of are excluded from the loaded prior state."""
    await run_baseline_ingestion(db_session, api_key="")
    await publish_canonical_geodata(
        db_session,
        dataset_keys=["train_station"],
        as_of=date(2026, 2, 24),
    )
    await db_session.flush()

    # Loading state with same as_of should exclude everything from that date.
    state = await _load_reconciliation_state_from_db(
        db_session,
        dataset_key="train_station",
        as_of=date(2026, 2, 24),
    )
    for version in state.versions:
        assert version.effective_from < date(2026, 2, 24)
    for audit in state.source_audits:
        assert audit.observed_at < date(2026, 2, 24)


async def test_db_backed_state_detects_and_applies_field_change(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    """Material field changes are detected and applied across DB-backed runs.

    First run publishes with lifecycle_state "planned"; second run publishes with
    "operational".  The DB-backed prior state lets the reconciliation detect the
    material change.  The publication code then updates the amenity row in place
    (the ``Amenity`` table schema uses a unique amenity_id; temporal audit is
    tracked in ``AmenitySourceRef`` rows).

    "EW11" (Lavender) is chosen because it is a single-code station in the
    per-code fixture, giving a stable unique stn_code identity.
    """
    baseline = json.loads(
        (_PROJECT_ROOT / "config" / "geodata_baselines" / "train_stations.json").read_text()
    )
    # Use "EW11" (Lavender) — unique single-code station in the per-code fixture.
    target_code = "EW11"
    assert any(row.get("stn_code") == target_code for row in baseline)

    # Write first snapshot: change EW11 lifecycle_state to "planned".
    payload_v1 = [
        {**row, "lifecycle_state": "planned"} if row.get("stn_code") == target_code else row
        for row in baseline
    ]
    path_v1 = tmp_path / "train_stations_v1.json"
    path_v1.write_text(json.dumps(payload_v1))
    config_v1 = _rewrite_dataset_path(tmp_path=tmp_path, dataset_key="train_station", path=path_v1)
    config_v1 = _rename_config(config_v1, tmp_path / "config_v1.yaml")

    await run_baseline_ingestion(
        db_session, dataset_keys=["train_station"], config_path=config_v1, api_key=""
    )
    first_pub = await publish_canonical_geodata(
        db_session,
        dataset_keys=["train_station"],
        as_of=date(2026, 2, 10),
        config_path=config_v1,
    )
    assert first_pub.failed == 0
    await db_session.flush()

    lavender_v1 = (
        await db_session.execute(
            select(Amenity).where(
                Amenity.primary_source_reference == target_code,
                Amenity.effective_to.is_(None),
            )
        )
    ).scalar_one()
    assert lavender_v1.status.value == "planned"
    amenity_id_before = lavender_v1.amenity_id

    # Write second snapshot: restore EW11 lifecycle_state to "operational".
    payload_v2 = [
        {**row, "lifecycle_state": "operational"} if row.get("stn_code") == target_code else row
        for row in baseline
    ]
    path_v2 = tmp_path / "train_stations_v2.json"
    path_v2.write_text(json.dumps(payload_v2))
    config_v2 = _rewrite_dataset_path(tmp_path=tmp_path, dataset_key="train_station", path=path_v2)
    config_v2 = _rename_config(config_v2, tmp_path / "config_v2.yaml")

    await run_baseline_ingestion(
        db_session, dataset_keys=["train_station"], config_path=config_v2, api_key=""
    )
    second_pub = await publish_canonical_geodata(
        db_session,
        dataset_keys=["train_station"],
        as_of=date(2026, 2, 20),
        config_path=config_v2,
    )
    assert second_pub.failed == 0
    await db_session.flush()

    # The amenity_id remains stable (it is derived from the match_key).
    await db_session.refresh(lavender_v1)
    assert lavender_v1.amenity_id == amenity_id_before

    # The publication code updates the row in-place when a material change is found.
    # The status should now reflect the new "operational" value.
    assert lavender_v1.status.value == "operational"
    assert lavender_v1.effective_to is None

    # DB-backed prior state is confirmed if the reconciliation ran (updated count > 0).
    assert second_pub.results[0].updated > 0


async def test_db_backed_state_closure_removes_amenity_removed_from_source(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    """Amenities removed from authoritative source are closed on second publish run.

    "EW11" (Lavender) is used because it is a single-code station in the
    per-code fixture; removing it from the snapshot should unambiguously
    close its single canonical version.
    """
    baseline = json.loads(
        (_PROJECT_ROOT / "config" / "geodata_baselines" / "train_stations.json").read_text()
    )
    # Use "EW11" (Lavender) — unique single-code station in the per-code fixture.
    target_code = "EW11"
    assert any(row.get("stn_code") == target_code for row in baseline)

    # First run: full dataset.
    await run_baseline_ingestion(db_session, api_key="")
    await publish_canonical_geodata(
        db_session,
        dataset_keys=["train_station"],
        as_of=date(2026, 2, 24),
    )
    await db_session.flush()

    amenity_before = (
        await db_session.execute(
            select(Amenity).where(Amenity.primary_source_reference == target_code)
        )
    ).scalar_one()
    assert amenity_before.effective_to is None

    # Second run: dataset with EW11 removed.
    trimmed = [row for row in baseline if row.get("stn_code") != target_code]
    trimmed_path = tmp_path / "train_stations_trimmed2.json"
    trimmed_path.write_text(json.dumps(trimmed))
    config_path = _rewrite_dataset_path(
        tmp_path=tmp_path, dataset_key="train_station", path=trimmed_path
    )
    await run_baseline_ingestion(
        db_session, dataset_keys=["train_station"], config_path=config_path, api_key=""
    )
    await publish_canonical_geodata(
        db_session,
        dataset_keys=["train_station"],
        as_of=date(2026, 2, 25),
        config_path=config_path,
    )
    await db_session.flush()

    await db_session.refresh(amenity_before)
    assert amenity_before.effective_to == date(2026, 2, 25)


async def test_db_backed_prior_state_source_audits_carry_authoritative_flags(
    db_session: AsyncSession,
) -> None:
    """Source audits loaded from DB should carry correct selected_for_canonical flags."""
    await run_baseline_ingestion(db_session, api_key="")
    await publish_canonical_geodata(
        db_session,
        dataset_keys=["train_station"],
        as_of=date(2026, 2, 24),
    )
    await db_session.flush()

    state = await _load_reconciliation_state_from_db(
        db_session,
        dataset_key="train_station",
        as_of=date(2026, 2, 25),
    )

    # At least one audit should be flagged as selected for canonical.
    selected = [a for a in state.source_audits if a.selected_for_canonical]
    assert len(selected) > 0

    # Every amenity_id in selected audits should appear in versions.
    version_ids = {v.amenity_id for v in state.versions}
    for audit in selected:
        assert audit.amenity_id in version_ids


def _rewrite_dataset_path(
    *,
    tmp_path: Path,
    dataset_key: str,
    path: Path,
) -> Path:
    config = yaml.safe_load(_DEFAULT_GEODATA_CONFIG.read_text()) or {}
    datasets: dict[str, Any] = config["datasets"]
    primary = datasets[dataset_key]["primary"]
    primary["path"] = str(path)
    primary["extraction_method"] = "fixture_json"
    primary.pop("dataset_id", None)
    # Clear fallbacks so only the rewritten primary is used
    datasets[dataset_key]["fallbacks"] = []
    temp_config = tmp_path / "geodata_sources.override.yaml"
    temp_config.write_text(yaml.safe_dump(config))
    return temp_config


def _rename_config(src: Path, dst: Path) -> Path:
    """Copy a config file to a new path (for unique per-test config files)."""
    dst.write_text(src.read_text())
    return dst


async def test_a_cut_or_missing_list_leaves_the_published_one(
    db_session: AsyncSession, monkeypatch
) -> None:
    """REQ-property-map-data-products-013, REQ-property-map-data-products-014."""
    listed = 40

    async def _load(source, **_: Any) -> Any:
        if not listed:
            raise ValueError("no basemap")
        return [
            {"id": f"osm:{n}", "name": f"Park {n}", "lat": 1.3 + n / 1000, "lon": 103.8}
            for n in range(listed)
        ]

    async def _refresh(*, accept_smaller: bool = False) -> tuple[int, int]:
        done = await run_baseline_ingestion(
            db_session, dataset_keys=["park"], api_key="key", accept_smaller=accept_smaller
        )
        await publish_canonical_geodata(db_session, dataset_keys=["park"], as_of=date(2026, 2, 24))
        live = (
            select(func.count())
            .select_from(Amenity)
            .join(FacilityType, FacilityType.id == Amenity.facility_type_id)
            .where(FacilityType.code == "park", Amenity.effective_to.is_(None))
        )
        return done.failed, await db_session.scalar(live) or 0

    monkeypatch.setattr(baseline_module, "_load_source_payload_with_retry", _load)
    assert await _refresh() == (0, 40)
    listed = 19
    assert await _refresh() == (1, 40)
    listed = 0
    # The sample park must not appear.
    assert await _refresh() == (1, 40)
    listed = 19
    assert (await _refresh(accept_smaller=True))[0] == 0


# --- Wave 1 regression tests (S5-04 un-geocoded community-facility fail-closed guard) ---


async def test_publish_community_dataset_fails_closed_when_over_half_rows_lack_coords(
    monkeypatch,
) -> None:
    from types import SimpleNamespace

    import main.geodata.publication as pub_module
    from main.geodata.source_config import load_geodata_source_policies

    policy = load_geodata_source_policies()["school"]
    # 4 out of 6 rows lack coordinates (66.7% > 50%, total >= 5) -> must fail closed.
    payload = [
        {
            "external_id": "SCH-1",
            "name": "School 1",
            "lat": 1.31,
            "lon": 103.81,
            "lifecycle_state": "operational",
        },
        {
            "external_id": "SCH-2",
            "name": "School 2",
            "lat": 1.32,
            "lon": 103.82,
            "lifecycle_state": "operational",
        },
        {"external_id": "SCH-3", "name": "School 3", "lifecycle_state": "operational"},
        {"external_id": "SCH-4", "name": "School 4", "lifecycle_state": "operational"},
        {"external_id": "SCH-5", "name": "School 5", "lifecycle_state": "operational"},
        {"external_id": "SCH-6", "name": "School 6", "lifecycle_state": "operational"},
    ]
    fake_snapshot = SimpleNamespace(normalized_payload=payload)

    async def _fake_candidates(_session: Any, *, dataset_key: str, policy: Any) -> list[Any]:
        del dataset_key
        return [(0, policy.primary.source_name, fake_snapshot)]

    logged_warnings: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(pub_module, "_load_snapshot_candidates", _fake_candidates)
    monkeypatch.setattr(
        pub_module.logger,
        "warning",
        lambda event, **kw: logged_warnings.append((event, kw)),
    )

    result = await pub_module._publish_amenity_dataset(
        SimpleNamespace(),  # type: ignore[arg-type]
        dataset_key="school",
        policy=policy,
        as_of=date(2026, 3, 17),
    )

    assert result.status == "failed"
    assert result.message is not None and "4/6" in result.message
    assert any(
        event == "geodata_publication_skipped_unlocated_community_rows"
        and kw.get("skipped_count") == 4
        and kw.get("total_rows") == 6
        for event, kw in logged_warnings
    )
