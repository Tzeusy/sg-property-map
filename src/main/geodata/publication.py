"""Publish canonical geodata tables from latest source snapshots."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from main.config.logging import get_logger
from main.config.transport_styles import resolve_train_line_style
from main.geodata.adapters import GEO_DATASET_KEYS
from main.geodata.source_config import DatasetSourcePolicy, load_geodata_source_policies
from main.models.geo_source_snapshot import GeoSourceSnapshot
from main.models.geodata import (
    Amenity,
    AmenitySourceRef,
    FacilityFamily,
    FacilityType,
    GeoLifecycleStatus,
    RailLine,
    RailLineSegment,
    RailStation,
    RailStationLine,
)
from main.services.geodata_reconciliation import (
    AmenityReconciliationState,
    AmenitySourceAudit,
    CanonicalAmenityVersion,
    RawAuditValue,
    SourceAmenityRecord,
    SourcePrecedencePolicy,
    reconcile_amenity_snapshot,
)

logger = get_logger(__name__, service="geodata_publication")

_SINGAPORE_TZ = ZoneInfo("Asia/Singapore")
_AMENITY_DATASET_KEYS: tuple[str, ...] = (
    "train_station",
    "train_station_exit",
    "bus_stop",
    "hawker_centre",
    "shopping_mall",
    "sports_facility",
    "supermarket",
    "school",
    "preschool",
    "childcare",
    "hospital",
    "park",
    "police_station",
)
_COMMUNITY_FACILITY_DATASET_KEYS: tuple[str, ...] = (
    "school",
    "preschool",
    "childcare",
    "hospital",
    "park",
    "police_station",
)
_COMMUNITY_UNLOCATED_MIN_TOTAL = 5
_COMMUNITY_UNLOCATED_MAX_RATIO = 0.5
_TRANSIT_DATASET_KEY = "transit_topology"
# Relational datasets that are ingested as snapshots but have no canonical
# spatial table to publish into (coordinates come from joining related tables).
_RELATIONAL_DATASET_KEYS: tuple[str, ...] = (
    "bus_route",
    "bus_service",
)


@dataclass(slots=True, frozen=True)
class CanonicalPublicationResult:
    """Publication result for one dataset."""

    dataset_key: str
    status: str
    source_name: str | None
    inserted: int
    updated: int
    closed: int
    message: str | None = None


@dataclass(slots=True, frozen=True)
class CanonicalPublicationSummary:
    """Aggregate publication result across datasets."""

    results: tuple[CanonicalPublicationResult, ...]

    @property
    def published(self) -> int:
        return sum(1 for row in self.results if row.status == "published")

    @property
    def skipped(self) -> int:
        return sum(1 for row in self.results if row.status == "skipped")

    @property
    def failed(self) -> int:
        return sum(1 for row in self.results if row.status == "failed")


async def publish_canonical_geodata(
    session: AsyncSession,
    *,
    dataset_keys: list[str] | None = None,
    as_of: date | None = None,
    config_path: Path | None = None,
    allow_high_unlocated_rate: bool = False,
) -> CanonicalPublicationSummary:
    """Publish canonical geodata records from latest published snapshots."""
    policies = load_geodata_source_policies(config_path)
    selected_keys = _resolve_dataset_keys(dataset_keys)
    resolved_as_of = _resolve_as_of(as_of)

    results: list[CanonicalPublicationResult] = []
    for dataset_key in selected_keys:
        policy = policies[dataset_key]
        if dataset_key in _AMENITY_DATASET_KEYS:
            result = await _publish_amenity_dataset(
                session,
                dataset_key=dataset_key,
                policy=policy,
                as_of=resolved_as_of,
                allow_high_unlocated_rate=allow_high_unlocated_rate,
            )
        elif dataset_key in _RELATIONAL_DATASET_KEYS:
            result = await _publish_relational_dataset(
                session,
                dataset_key=dataset_key,
                policy=policy,
                as_of=resolved_as_of,
            )
        else:
            result = await _publish_transit_dataset(
                session,
                dataset_key=dataset_key,
                policy=policy,
                as_of=resolved_as_of,
            )
        results.append(result)

    return CanonicalPublicationSummary(results=tuple(results))


def _resolve_as_of(as_of: date | None) -> date:
    if as_of is not None:
        return as_of
    return datetime.now(_SINGAPORE_TZ).date()


def _resolve_dataset_keys(dataset_keys: list[str] | None) -> tuple[str, ...]:
    if not dataset_keys or "all" in dataset_keys:
        return GEO_DATASET_KEYS

    unknown = sorted(set(dataset_keys) - set(GEO_DATASET_KEYS))
    if unknown:
        msg = f"Unknown dataset key(s): {', '.join(unknown)}"
        raise ValueError(msg)
    return tuple(key for key in GEO_DATASET_KEYS if key in set(dataset_keys))


async def _publish_amenity_dataset(
    session: AsyncSession,
    *,
    dataset_key: str,
    policy: DatasetSourcePolicy,
    as_of: date,
    allow_high_unlocated_rate: bool = False,
) -> CanonicalPublicationResult:
    snapshots = await _load_snapshot_candidates(session, dataset_key=dataset_key, policy=policy)
    available = [item for item in snapshots if item[2] is not None]
    if not available:
        return CanonicalPublicationResult(
            dataset_key=dataset_key,
            status="failed",
            source_name=None,
            inserted=0,
            updated=0,
            closed=0,
            message="no published snapshots available for primary or fallback sources",
        )

    records: list[SourceAmenityRecord] = []
    source_priority: dict[str, int] = {}
    total_incoming_rows = 0
    skipped_missing_coords = 0
    for rank, source_name, snapshot in available:
        if snapshot is None:
            continue
        source_priority[source_name.lower()] = rank
        payload = snapshot.normalized_payload
        if not isinstance(payload, list):
            return CanonicalPublicationResult(
                dataset_key=dataset_key,
                status="failed",
                source_name=source_name,
                inserted=0,
                updated=0,
                closed=0,
                message="normalized payload must be an array for amenity datasets",
            )
        for raw_row in payload:
            if not isinstance(raw_row, dict):
                return CanonicalPublicationResult(
                    dataset_key=dataset_key,
                    status="failed",
                    source_name=source_name,
                    inserted=0,
                    updated=0,
                    closed=0,
                    message="normalized payload rows must be JSON objects",
                )
            total_incoming_rows += 1
            status = _coerce_status(raw_row.get("lifecycle_state"))
            lat = _to_float_or_none(raw_row.get("lat"))
            lon = _to_float_or_none(raw_row.get("lon"))
            if lat is None or lon is None:
                if dataset_key in _COMMUNITY_FACILITY_DATASET_KEYS:
                    # Community-facility sources may contain unresolved rows from
                    # geocoding stages; count them and fail closed if too many
                    # rows lack coordinates.
                    skipped_missing_coords += 1
                    continue
                return CanonicalPublicationResult(
                    dataset_key=dataset_key,
                    status="failed",
                    source_name=source_name,
                    inserted=0,
                    updated=0,
                    closed=0,
                    message="normalized amenity payload must include numeric lat/lon",
                )
            # For schools, use the extracted subtype from attributes;
            # otherwise the dataset key.
            attrs = raw_row.get("attributes") or {}
            facility_type_code = (
                attrs.get("_school_subtype", "mixed_level")
                if dataset_key == "school"
                else dataset_key
            )
            records.append(
                SourceAmenityRecord(
                    source_system=source_name,
                    source_reference=str(raw_row.get("external_id", "")).strip(),
                    facility_family=dataset_key,
                    facility_type=facility_type_code,
                    name=str(raw_row.get("name", "")).strip(),
                    lat=lat,
                    lon=lon,
                    status=status.value,
                    raw_values=dict(attrs),
                )
            )

    if skipped_missing_coords > 0 and total_incoming_rows > 0:
        skipped_ratio = skipped_missing_coords / total_incoming_rows
        logger.warning(
            "geodata_publication_skipped_unlocated_community_rows",
            dataset_key=dataset_key,
            skipped_count=skipped_missing_coords,
            total_rows=total_incoming_rows,
            skipped_ratio=round(skipped_ratio, 4),
        )
        if (
            not allow_high_unlocated_rate
            and dataset_key in _COMMUNITY_FACILITY_DATASET_KEYS
            and total_incoming_rows >= _COMMUNITY_UNLOCATED_MIN_TOTAL
            and skipped_ratio > _COMMUNITY_UNLOCATED_MAX_RATIO
        ):
            return CanonicalPublicationResult(
                dataset_key=dataset_key,
                status="failed",
                source_name=available[0][1],
                inserted=0,
                updated=0,
                closed=0,
                message=(
                    f"{skipped_missing_coords}/{total_incoming_rows} rows lack coordinates "
                    f"({skipped_ratio:.0%} > 50%); refusing to publish partial dataset"
                ),
            )

    precedence = SourcePrecedencePolicy.government_first(
        authoritative_sources=(policy.primary.source_name,),
        source_priority=source_priority,
    )
    prior_state = await _load_reconciliation_state_from_db(
        session,
        dataset_key=dataset_key,
        as_of=as_of,
    )
    state = reconcile_amenity_snapshot(
        records,
        as_of=as_of,
        current_state=prior_state,
        precedence=precedence,
    )
    active_versions = state.active_versions(as_of)
    selected_audits = {
        audit.amenity_id: audit
        for audit in state.source_audits
        if audit.selected_for_canonical and audit.observed_at == as_of
    }

    ft_id_map = await _facility_type_id_map(session, dataset_key)
    all_ft_ids = list(ft_id_map.values())
    amenity_rows = list(
        (
            await session.execute(
                select(Amenity).where(Amenity.facility_type_id.in_(all_ft_ids))
            )
        )
        .scalars()
        .all()
    )
    amenities_by_id = {row.amenity_id: row for row in amenity_rows}

    inserted = 0
    updated = 0
    closed = 0
    selected_ids: set[str] = set()

    for amenity_id, version in sorted(active_versions.items()):
        selected_audit = selected_audits.get(amenity_id)
        if selected_audit is None:
            continue
        selected_ids.add(amenity_id)
        status = _coerce_status(version.status)
        resolved_ft_id = ft_id_map.get(version.facility_type) or ft_id_map.get(dataset_key)
        if resolved_ft_id is None:
            resolved_ft_id = next(iter(all_ft_ids))
        existing = amenities_by_id.get(amenity_id)
        if existing is None:
            created = Amenity(
                amenity_id=amenity_id,
                name=version.name,
                facility_type_id=resolved_ft_id,
                lat=version.lat,
                lon=version.lon,
                status=status,
                effective_from=as_of,
                effective_to=None,
                primary_source_system=selected_audit.source_system,
                primary_source_reference=selected_audit.source_reference,
            )
            session.add(created)
            amenities_by_id[amenity_id] = created
            inserted += 1
            continue

        row_changed = (
            existing.name != version.name
            or existing.lat != version.lat
            or existing.lon != version.lon
            or existing.status != status
            or existing.effective_to is not None
            or existing.primary_source_system != selected_audit.source_system
            or existing.primary_source_reference != selected_audit.source_reference
            or existing.facility_type_id != resolved_ft_id
        )
        if row_changed:
            existing.name = version.name
            existing.lat = version.lat
            existing.lon = version.lon
            existing.status = status
            existing.facility_type_id = resolved_ft_id
            existing.effective_to = None
            existing.primary_source_system = selected_audit.source_system
            existing.primary_source_reference = selected_audit.source_reference
            updated += 1

    for existing in amenities_by_id.values():
        if existing.amenity_id in selected_ids:
            continue
        if _is_active_on(existing.effective_from, existing.effective_to, as_of):
            _deactivate_effective_version(existing, as_of=as_of)
            closed += 1

    await session.flush()

    ref_rows = (
        await session.execute(
            select(AmenitySourceRef)
            .join(Amenity, Amenity.id == AmenitySourceRef.amenity_id)
            .where(Amenity.facility_type_id.in_(all_ft_ids))
        )
    ).scalars()
    existing_refs = {
        (row.source_system.lower(), row.source_reference): row for row in ref_rows
    }

    seen_refs: set[tuple[str, str]] = set()
    for audit in state.source_audits:
        amenity_row = amenities_by_id.get(audit.amenity_id)
        if amenity_row is None:
            continue
        source_system = audit.source_system.lower()
        source_reference = audit.source_reference
        key = (source_system, source_reference)
        seen_refs.add(key)

        status = _coerce_status(audit.raw_values.get("status"))
        source_payload = dict(audit.raw_values)
        source_payload["match_key"] = audit.match_key
        source_payload["selected_for_canonical"] = audit.selected_for_canonical

        existing_ref = existing_refs.get(key)
        if existing_ref is None:
            created_ref = AmenitySourceRef(
                amenity_id=amenity_row.id,
                source_system=source_system,
                source_reference=source_reference,
                source_payload=source_payload,
                observed_name=str(audit.raw_values.get("name") or amenity_row.name),
                observed_lat=_coerce_float(audit.raw_values.get("lat"), amenity_row.lat),
                observed_lon=_coerce_float(audit.raw_values.get("lon"), amenity_row.lon),
                status=status,
                effective_from=as_of,
                effective_to=None,
            )
            session.add(created_ref)
            existing_refs[key] = created_ref
            inserted += 1
            continue

        ref_changed = (
            existing_ref.amenity_id != amenity_row.id
            or existing_ref.source_payload != source_payload
            or existing_ref.observed_name != str(audit.raw_values.get("name") or amenity_row.name)
            or existing_ref.observed_lat
            != _coerce_float(audit.raw_values.get("lat"), amenity_row.lat)
            or existing_ref.observed_lon
            != _coerce_float(audit.raw_values.get("lon"), amenity_row.lon)
            or existing_ref.status != status
            or existing_ref.effective_to is not None
        )
        if ref_changed:
            existing_ref.amenity_id = amenity_row.id
            existing_ref.source_payload = source_payload
            existing_ref.observed_name = str(audit.raw_values.get("name") or amenity_row.name)
            existing_ref.observed_lat = _coerce_float(audit.raw_values.get("lat"), amenity_row.lat)
            existing_ref.observed_lon = _coerce_float(audit.raw_values.get("lon"), amenity_row.lon)
            existing_ref.status = status
            existing_ref.effective_to = None
            updated += 1

    for key, existing_ref in existing_refs.items():
        if key in seen_refs:
            continue
        if _is_active_on(existing_ref.effective_from, existing_ref.effective_to, as_of):
            _deactivate_effective_version(existing_ref, as_of=as_of)
            closed += 1

    await session.flush()

    status = "published" if (inserted or updated or closed) else "skipped"
    return CanonicalPublicationResult(
        dataset_key=dataset_key,
        status=status,
        source_name=available[0][1],
        inserted=inserted,
        updated=updated,
        closed=closed,
        message=None if status == "published" else "no canonical changes",
    )


async def _publish_relational_dataset(
    session: AsyncSession,
    *,
    dataset_key: str,
    policy: DatasetSourcePolicy,
    as_of: date,
) -> CanonicalPublicationResult:
    """Handle publication for relational datasets that lack canonical spatial tables.

    Bus routes and bus services are ingested as source snapshots but do not have
    dedicated canonical spatial DB tables (coordinates come from joining related
    tables like bus_stop).  These datasets are snapshot-only: the data is
    available via :class:`~main.models.geo_source_snapshot.GeoSourceSnapshot`
    rows written during baseline ingestion.  Publication always returns
    ``"skipped"`` to signal that there are no canonical table writes to perform
    — this is the expected idempotent state for these dataset types.
    """
    snapshots = await _load_snapshot_candidates(session, dataset_key=dataset_key, policy=policy)
    available = [item for item in snapshots if item[2] is not None]
    if not available:
        return CanonicalPublicationResult(
            dataset_key=dataset_key,
            status="failed",
            source_name=None,
            inserted=0,
            updated=0,
            closed=0,
            message="no published snapshots available for primary or fallback sources",
        )

    _, source_name, snapshot = available[0]
    record_count = snapshot.record_count if snapshot else 0
    return CanonicalPublicationResult(
        dataset_key=dataset_key,
        status="skipped",
        source_name=source_name,
        inserted=0,
        updated=0,
        closed=0,
        message=(
            f"relational dataset — {record_count} records ingested as snapshot, "
            "no spatial canonical table to publish into"
        ),
    )


async def _publish_transit_dataset(
    session: AsyncSession,
    *,
    dataset_key: str,
    policy: DatasetSourcePolicy,
    as_of: date,
) -> CanonicalPublicationResult:
    snapshots = await _load_snapshot_candidates(session, dataset_key=dataset_key, policy=policy)
    available = [item for item in snapshots if item[2] is not None]
    if not available:
        return CanonicalPublicationResult(
            dataset_key=dataset_key,
            status="failed",
            source_name=None,
            inserted=0,
            updated=0,
            closed=0,
            message="no published snapshots available for primary or fallback sources",
        )

    source_name, snapshot = available[0][1], available[0][2]
    if snapshot is None or not isinstance(snapshot.normalized_payload, dict):
        return CanonicalPublicationResult(
            dataset_key=dataset_key,
            status="failed",
            source_name=source_name,
            inserted=0,
            updated=0,
            closed=0,
            message="normalized payload must be an object for transit topology",
        )

    payload = snapshot.normalized_payload
    lines_payload_raw = payload.get("lines")
    stations_payload_raw = payload.get("stations")
    segments_payload_raw = payload.get("segments")
    station_lines_payload_raw = payload.get("station_lines")
    if not all(
        isinstance(rows, list)
        for rows in (
            lines_payload_raw,
            stations_payload_raw,
            segments_payload_raw,
            station_lines_payload_raw,
        )
    ):
        return CanonicalPublicationResult(
            dataset_key=dataset_key,
            status="failed",
            source_name=source_name,
            inserted=0,
            updated=0,
            closed=0,
            message="transit payload requires lines/stations/segments/station_lines arrays",
        )
    lines_payload = cast(list[object], lines_payload_raw)
    stations_payload = cast(list[object], stations_payload_raw)
    segments_payload = cast(list[object], segments_payload_raw)
    station_lines_payload = cast(list[object], station_lines_payload_raw)

    inserted = 0
    updated = 0
    closed = 0

    line_rows = list((await session.execute(select(RailLine))).scalars().all())
    lines_by_code = {row.line_code.upper(): row for row in line_rows}
    seen_lines: set[str] = set()
    for raw_line in lines_payload:
        if not isinstance(raw_line, dict):
            continue
        line_row = _coerce_mapping(raw_line)
        line_code = str(line_row.get("line_code", "")).strip().upper()
        if not line_code:
            continue
        style = resolve_train_line_style(line_code)
        attrs = _coerce_mapping(line_row.get("attributes"))
        line_name = style.line_name if style else str(line_row.get("line_name", "")).strip()
        color_hex = style.color_hex if style else _coerce_color(attrs.get("line_color"))
        status = _coerce_status(line_row.get("lifecycle_state"))

        seen_lines.add(line_code)
        existing = lines_by_code.get(line_code)
        if existing is None:
            created = RailLine(
                line_code=line_code,
                name=line_name or line_code,
                color_hex=color_hex,
                status=status,
                effective_from=as_of,
                effective_to=None,
            )
            session.add(created)
            lines_by_code[line_code] = created
            inserted += 1
            continue

        if (
            existing.name != (line_name or line_code)
            or existing.color_hex != color_hex
            or existing.status != status
            or existing.effective_to is not None
        ):
            existing.name = line_name or line_code
            existing.color_hex = color_hex
            existing.status = status
            existing.effective_to = None
            updated += 1

    for line in lines_by_code.values():
        if line.line_code.upper() in seen_lines:
            continue
        if _is_active_on(line.effective_from, line.effective_to, as_of):
            _deactivate_effective_version(line, as_of=as_of)
            closed += 1

    await session.flush()

    station_rows = list((await session.execute(select(RailStation))).scalars().all())
    stations_by_code = {row.station_code.upper(): row for row in station_rows}
    seen_stations: set[str] = set()
    for raw_station in stations_payload:
        if not isinstance(raw_station, dict):
            continue
        station_row = _coerce_mapping(raw_station)
        station_code = str(station_row.get("station_code", "")).strip().upper()
        if not station_code:
            continue
        status = _coerce_status(station_row.get("lifecycle_state"))
        name = str(station_row.get("station_name", "")).strip() or station_code
        lat = _to_float_or_none(station_row.get("lat"))
        lon = _to_float_or_none(station_row.get("lon"))
        if lat is None or lon is None:
            continue
        seen_stations.add(station_code)
        existing = stations_by_code.get(station_code)
        if existing is None:
            created = RailStation(
                station_code=station_code,
                name=name,
                lat=lat,
                lon=lon,
                status=status,
                effective_from=as_of,
                effective_to=None,
            )
            session.add(created)
            stations_by_code[station_code] = created
            inserted += 1
            continue

        if (
            existing.name != name
            or existing.lat != lat
            or existing.lon != lon
            or existing.status != status
            or existing.effective_to is not None
        ):
            existing.name = name
            existing.lat = lat
            existing.lon = lon
            existing.status = status
            existing.effective_to = None
            updated += 1

    for station in stations_by_code.values():
        if station.station_code.upper() in seen_stations:
            continue
        if _is_active_on(station.effective_from, station.effective_to, as_of):
            _deactivate_effective_version(station, as_of=as_of)
            closed += 1

    await session.flush()

    active_segments = (
        await session.execute(
            select(RailLineSegment, RailLine.line_code)
            .join(RailLine, RailLine.id == RailLineSegment.rail_line_id)
            .where(
                _active_clause(
                    RailLineSegment.effective_from,
                    RailLineSegment.effective_to,
                    as_of,
                )
            )
        )
    ).all()
    segments_by_key = {
        (line_code.upper(), segment.segment_order): segment
        for segment, line_code in active_segments
    }
    seen_segments: set[tuple[str, int]] = set()
    for raw_segment in segments_payload:
        if not isinstance(raw_segment, dict):
            continue
        segment_row = _coerce_mapping(raw_segment)
        line_code = str(segment_row.get("line_code", "")).strip().upper()
        line = lines_by_code.get(line_code)
        if line is None:
            continue
        segment_order = _to_int_or_none(segment_row.get("sequence"))
        if segment_order is None:
            continue
        path = _coerce_path(segment_row.get("path"))
        if not path:
            continue
        bounds = _path_bounds(path)
        status = _coerce_status(segment_row.get("lifecycle_state"))
        key = (line_code, segment_order)
        seen_segments.add(key)
        existing = segments_by_key.get(key)
        if existing is None:
            session.add(
                RailLineSegment(
                    rail_line_id=line.id,
                    segment_order=segment_order,
                    min_lat=bounds["min_lat"],
                    max_lat=bounds["max_lat"],
                    min_lon=bounds["min_lon"],
                    max_lon=bounds["max_lon"],
                    start_lat=path[0][1],
                    start_lon=path[0][0],
                    end_lat=path[-1][1],
                    end_lon=path[-1][0],
                    path_json=path,
                    status=status,
                    effective_from=as_of,
                    effective_to=None,
                )
            )
            inserted += 1
            continue

        changed = _segment_changed(existing, line.id, status, path, bounds)
        if not changed:
            continue
        if existing.effective_from == as_of:
            existing.rail_line_id = line.id
            existing.min_lat = bounds["min_lat"]
            existing.max_lat = bounds["max_lat"]
            existing.min_lon = bounds["min_lon"]
            existing.max_lon = bounds["max_lon"]
            existing.start_lat = path[0][1]
            existing.start_lon = path[0][0]
            existing.end_lat = path[-1][1]
            existing.end_lon = path[-1][0]
            existing.path_json = path
            existing.status = status
            existing.effective_to = None
            updated += 1
        else:
            _deactivate_effective_version(existing, as_of=as_of)
            session.add(
                RailLineSegment(
                    rail_line_id=line.id,
                    segment_order=segment_order,
                    min_lat=bounds["min_lat"],
                    max_lat=bounds["max_lat"],
                    min_lon=bounds["min_lon"],
                    max_lon=bounds["max_lon"],
                    start_lat=path[0][1],
                    start_lon=path[0][0],
                    end_lat=path[-1][1],
                    end_lon=path[-1][0],
                    path_json=path,
                    status=status,
                    effective_from=as_of,
                    effective_to=None,
                )
            )
            inserted += 1
            closed += 1

    for key, segment in segments_by_key.items():
        if key in seen_segments:
            continue
        if _is_active_on(segment.effective_from, segment.effective_to, as_of):
            _deactivate_effective_version(segment, as_of=as_of)
            closed += 1

    await session.flush()

    active_station_lines = (
        await session.execute(
            select(RailStationLine, RailStation.station_code, RailLine.line_code)
            .join(RailStation, RailStation.id == RailStationLine.rail_station_id)
            .join(RailLine, RailLine.id == RailStationLine.rail_line_id)
            .where(
                _active_clause(
                    RailStationLine.effective_from,
                    RailStationLine.effective_to,
                    as_of,
                )
            )
        )
    ).all()
    station_lines_by_key = {
        (station_code.upper(), line_code.upper()): row
        for row, station_code, line_code in active_station_lines
    }
    seen_station_lines: set[tuple[str, str]] = set()
    for raw_link in station_lines_payload:
        if not isinstance(raw_link, dict):
            continue
        link_row = _coerce_mapping(raw_link)
        station_code = str(link_row.get("station_code", "")).strip().upper()
        line_code = str(link_row.get("line_code", "")).strip().upper()
        station = stations_by_code.get(station_code)
        line = lines_by_code.get(line_code)
        if station is None or line is None:
            continue
        status = _coerce_status(link_row.get("lifecycle_state"))
        attrs = _coerce_mapping(link_row.get("attributes"))
        line_order = _coerce_int(attrs.get("line_order"))
        is_interchange = bool(attrs.get("is_interchange", False))
        key = (station_code, line_code)
        seen_station_lines.add(key)
        existing = station_lines_by_key.get(key)
        if existing is None:
            session.add(
                RailStationLine(
                    rail_station_id=station.id,
                    rail_line_id=line.id,
                    line_order=line_order,
                    is_interchange=is_interchange,
                    status=status,
                    effective_from=as_of,
                    effective_to=None,
                )
            )
            inserted += 1
            continue

        changed = (
            existing.rail_station_id != station.id
            or existing.rail_line_id != line.id
            or existing.line_order != line_order
            or existing.is_interchange != is_interchange
            or existing.status != status
            or existing.effective_to is not None
        )
        if not changed:
            continue
        if existing.effective_from == as_of:
            existing.rail_station_id = station.id
            existing.rail_line_id = line.id
            existing.line_order = line_order
            existing.is_interchange = is_interchange
            existing.status = status
            existing.effective_to = None
            updated += 1
        else:
            _deactivate_effective_version(existing, as_of=as_of)
            session.add(
                RailStationLine(
                    rail_station_id=station.id,
                    rail_line_id=line.id,
                    line_order=line_order,
                    is_interchange=is_interchange,
                    status=status,
                    effective_from=as_of,
                    effective_to=None,
                )
            )
            inserted += 1
            closed += 1

    for key, row in station_lines_by_key.items():
        if key in seen_station_lines:
            continue
        if _is_active_on(row.effective_from, row.effective_to, as_of):
            _deactivate_effective_version(row, as_of=as_of)
            closed += 1

    await session.flush()
    status = "published" if (inserted or updated or closed) else "skipped"
    return CanonicalPublicationResult(
        dataset_key=dataset_key,
        status=status,
        source_name=source_name,
        inserted=inserted,
        updated=updated,
        closed=closed,
        message=None if status == "published" else "no canonical changes",
    )


async def _load_reconciliation_state_from_db(
    session: AsyncSession,
    *,
    dataset_key: str,
    as_of: date,
) -> AmenityReconciliationState:
    """Load existing canonical amenity state from DB for a dataset.

    Reconstructs an ``AmenityReconciliationState`` from persisted
    ``Amenity`` and ``AmenitySourceRef`` rows so that subsequent calls to
    ``reconcile_amenity_snapshot`` have access to prior authoritative keys
    and existing version windows.  This is what gives the reconciliation
    layer proper DB-backed dedup, version-rollover, and authoritative
    closure semantics between runs.

    Only the state as it existed *before* ``as_of`` is loaded so that
    today's reconciliation run can re-derive any same-day changes cleanly.
    """
    facility_type = (
        await session.execute(select(FacilityType).where(FacilityType.code == dataset_key))
    ).scalar_one_or_none()
    if facility_type is None:
        return AmenityReconciliationState()

    amenity_rows = list(
        (
            await session.execute(
                select(Amenity).where(Amenity.facility_type_id == facility_type.id)
            )
        )
        .scalars()
        .all()
    )

    versions: list[CanonicalAmenityVersion] = []
    for row in amenity_rows:
        if row.effective_from >= as_of:
            # Skip same-day or future rows; the reconciliation will (re)derive these.
            continue
        versions.append(
            CanonicalAmenityVersion(
                amenity_id=row.amenity_id,
                match_key=_match_key_from_amenity_row(row),
                facility_family=dataset_key,
                facility_type=dataset_key,
                name=row.name,
                lat=row.lat,
                lon=row.lon,
                status=(
                    row.status.value
                    if isinstance(row.status, GeoLifecycleStatus)
                    else row.status
                ),
                effective_from=row.effective_from,
                effective_to=row.effective_to,
            )
        )

    amenity_ids = {row.amenity_id for row in amenity_rows}
    if not amenity_ids:
        return AmenityReconciliationState(versions=versions)

    ref_rows = list(
        (
            await session.execute(
                select(AmenitySourceRef, Amenity.amenity_id)
                .join(Amenity, Amenity.id == AmenitySourceRef.amenity_id)
                .where(Amenity.facility_type_id == facility_type.id)
            )
        )
        .all()
    )

    source_audits: list[AmenitySourceAudit] = []
    for ref, amenity_id_str in ref_rows:
        payload: dict[str, object] = ref.source_payload or {}
        match_key = str(payload.get("match_key") or "")
        selected_for_canonical = bool(payload.get("selected_for_canonical", False))
        raw_values: dict[str, RawAuditValue] = {
            key: val
            for key, val in payload.items()
            if key not in ("match_key", "selected_for_canonical")
            and isinstance(val, (str, int, float, bool, type(None)))
        }
        if ref.effective_from >= as_of:
            # Same-day or future source audits are excluded from prior state.
            continue
        source_audits.append(
            AmenitySourceAudit(
                amenity_id=amenity_id_str,
                match_key=match_key,
                source_system=ref.source_system,
                source_reference=ref.source_reference,
                observed_at=ref.effective_from,
                selected_for_canonical=selected_for_canonical,
                raw_values=raw_values,
            )
        )

    logger.debug(
        "loaded_reconciliation_state_from_db",
        dataset_key=dataset_key,
        as_of=as_of.isoformat(),
        versions=len(versions),
        source_audits=len(source_audits),
    )
    return AmenityReconciliationState(versions=versions, source_audits=source_audits)


def _match_key_from_amenity_row(row: Amenity) -> str:
    """Derive a match key from an existing amenity DB row.

    For amenities that were already reconciled and persisted, we retrieve
    the match key from the primary source ref's payload if available.
    Falls back to a synthetic key from the row's primary source reference.
    This synthetic fallback is only used for DB rows written before the
    source_payload field was populated, and ensures the reconciliation state
    is never missing a match_key.
    """
    # Prefer the match_key stored in the primary source ref payload.
    for ref in row.source_refs:
        if (
            ref.source_system.lower() == row.primary_source_system.lower()
            and ref.source_reference == row.primary_source_reference
            and ref.source_payload
        ):
            mk = ref.source_payload.get("match_key")
            if mk and isinstance(mk, str):
                return mk
    # Fallback: derive a synthetic match key from primary source reference.
    return f"{row.primary_source_system.lower()}|{row.primary_source_reference.lower()}"


async def _load_snapshot_candidates(
    session: AsyncSession,
    *,
    dataset_key: str,
    policy: DatasetSourcePolicy,
) -> list[tuple[int, str, GeoSourceSnapshot | None]]:
    real: list[tuple[int, str, GeoSourceSnapshot | None]] = []
    samples: list[tuple[int, str, GeoSourceSnapshot | None]] = []
    for rank, source in enumerate((policy.primary, *policy.fallbacks)):
        snapshot = await _latest_published_snapshot(
            session,
            dataset_key=dataset_key,
            source_name=source.source_name,
        )
        (samples if source.sample else real).append((rank, source.source_name, snapshot))
    # Sample rows are published only where nothing real ever was.
    return real if any(snapshot for _, _, snapshot in real) else real + samples


async def _latest_published_snapshot(
    session: AsyncSession,
    *,
    dataset_key: str,
    source_name: str,
) -> GeoSourceSnapshot | None:
    stmt: Select[tuple[GeoSourceSnapshot]] = (
        select(GeoSourceSnapshot)
        .where(
            GeoSourceSnapshot.dataset_key == dataset_key,
            GeoSourceSnapshot.source_name == source_name,
            GeoSourceSnapshot.status == "published",
        )
        .order_by(GeoSourceSnapshot.published_at.desc(), GeoSourceSnapshot.id.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _facility_type_id_map(
    session: AsyncSession, dataset_key: str
) -> dict[str, int]:
    """Return {code: id} for all FacilityTypes under the dataset's family."""
    ft = (
        await session.execute(select(FacilityType).where(FacilityType.code == dataset_key))
    ).scalar_one_or_none()
    if ft is not None:
        return {dataset_key: ft.id}
    family = (
        await session.execute(
            select(FacilityFamily).where(FacilityFamily.code == dataset_key)
        )
    ).scalar_one_or_none()
    if family is None:
        msg = f"No FacilityType or FacilityFamily found for dataset '{dataset_key}'"
        raise ValueError(msg)
    sibling_types = (
        await session.execute(
            select(FacilityType).where(FacilityType.facility_family_id == family.id)
        )
    ).scalars().all()
    if not sibling_types:
        msg = f"FacilityFamily '{dataset_key}' has no child FacilityType rows"
        raise ValueError(msg)
    return {ft.code: ft.id for ft in sibling_types}


async def _facility_type_id(session: AsyncSession, code: str) -> int:
    facility_type = (
        await session.execute(select(FacilityType).where(FacilityType.code == code))
    ).scalar_one_or_none()
    if facility_type is None:
        msg = f"facility type not found for dataset '{code}'"
        raise ValueError(msg)
    return facility_type.id


def _coerce_mapping(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return {str(key): val for key, val in value.items()}
    return {}


def _coerce_color(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().upper()
    if len(normalized) == 7 and normalized.startswith("#"):
        return normalized
    return None


def _coerce_int(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _coerce_float(value: object, fallback: float) -> float:
    if isinstance(value, bool):
        return float(int(value))
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return fallback
    return fallback


def _coerce_path(value: object) -> list[list[float]]:
    if not isinstance(value, list):
        return []
    path: list[list[float]] = []
    for point in value:
        if not isinstance(point, list) or len(point) != 2:
            continue
        lon = _to_float_or_none(point[0])
        lat = _to_float_or_none(point[1])
        if lon is None or lat is None:
            continue
        path.append([lon, lat])
    return path


def _to_float_or_none(value: Any) -> float | None:
    if isinstance(value, bool):
        return float(int(value))
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _to_int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _path_bounds(path: list[list[float]]) -> dict[str, float]:
    lons = [point[0] for point in path]
    lats = [point[1] for point in path]
    return {
        "min_lat": min(lats),
        "max_lat": max(lats),
        "min_lon": min(lons),
        "max_lon": max(lons),
    }


def _segment_changed(
    existing: RailLineSegment,
    line_id: int,
    status: GeoLifecycleStatus,
    path: list[list[float]],
    bounds: dict[str, float],
) -> bool:
    return (
        existing.rail_line_id != line_id
        or existing.status != status
        or existing.path_json != path
        or existing.min_lat != bounds["min_lat"]
        or existing.max_lat != bounds["max_lat"]
        or existing.min_lon != bounds["min_lon"]
        or existing.max_lon != bounds["max_lon"]
        or existing.start_lat != path[0][1]
        or existing.start_lon != path[0][0]
        or existing.end_lat != path[-1][1]
        or existing.end_lon != path[-1][0]
        or existing.effective_to is not None
    )


def _coerce_status(value: object) -> GeoLifecycleStatus:
    if isinstance(value, GeoLifecycleStatus):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        try:
            return GeoLifecycleStatus(normalized)
        except ValueError:
            pass
    return GeoLifecycleStatus.OPERATIONAL


def _active_clause(effective_from, effective_to, as_of: date):
    return and_(effective_from <= as_of, or_(effective_to.is_(None), effective_to > as_of))


def _is_active_on(effective_from: date, effective_to: date | None, as_of: date) -> bool:
    if effective_from > as_of:
        return False
    if effective_to is None:
        return True
    return effective_to > as_of


def _deactivate_effective_version(row: Any, *, as_of: date) -> None:
    """Deactivate a canonical version without violating strict date-window constraints.

    DB tables enforce ``effective_to > effective_from``. If a version created on
    ``as_of`` needs to be removed within the same publication day, represent that
    as a closed-status in-place row; otherwise close the validity window at ``as_of``.
    """
    effective_from = cast(date, row.effective_from)
    if effective_from == as_of:
        if hasattr(row, "status"):
            row.status = GeoLifecycleStatus.CLOSED
        row.effective_to = None
        return
    row.effective_to = as_of


def deterministic_amenity_id(match_key: str) -> str:
    """Return deterministic amenity id from reconciliation match key."""
    return hashlib.sha256(match_key.encode("utf-8")).hexdigest()[:24]
