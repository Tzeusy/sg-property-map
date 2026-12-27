"""Framework-neutral geodata application queries."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from main.application.queries.errors import ApplicationQueryValidationError
from main.application.queries.observability import (
    INTERNAL_QUERY_CONTEXT,
    ApplicationQueryContext,
    observed_application_query,
)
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
    RoadClassEnum,
    RoadLine,
    RoadLineSegment,
)
from main.models.property import Property
from main.services.neighborhood_scoring import (
    AmenityContribution,
    AmenityScoreResult,
    compute_neighborhood_amenity_score,
)

_SINGAPORE_TIMEZONE = ZoneInfo("Asia/Singapore")
_DEFAULT_VISIBLE_STATUSES = (GeoLifecycleStatus.OPERATIONAL,)
_CONSTRUCTION_VISIBLE_STATUSES = (
    GeoLifecycleStatus.OPERATIONAL,
    GeoLifecycleStatus.UNDER_CONSTRUCTION,
    GeoLifecycleStatus.PLANNED,
)


class FacilityTypeCode(StrEnum):
    TRAIN_STATION = "train_station"
    BUS_STOP = "bus_stop"
    HAWKER_CENTRE = "hawker_centre"
    SHOPPING_MALL = "shopping_mall"
    SUPERMARKET = "supermarket"
    SCHOOL = "school"
    PRIMARY_SCHOOL = "primary_school"
    SECONDARY_SCHOOL = "secondary_school"
    JUNIOR_COLLEGE = "junior_college"
    MIXED_LEVEL = "mixed_level"
    PRESCHOOL = "preschool"
    CHILDCARE = "childcare"
    HOSPITAL = "hospital"
    PARK = "park"
    POLICE_STATION = "police_station"
    SPORTS_FACILITY = "sports_facility"


class SportsSubtypeCode(StrEnum):
    ARCHERY_RANGE = "archery_range"
    ATHLETICS_TRACK = "athletics_track"
    BADMINTON_COURT = "badminton_court"
    BASKETBALL_COURT = "basketball_court"
    BOWLING_ALLEY = "bowling_alley"
    BOWLING_GREEN = "bowling_green"
    CLIMBING_WALL = "climbing_wall"
    CRICKET_FIELD = "cricket_field"
    CROQUET_COURT = "croquet_court"
    CUE_SPORTS = "cue_sports"
    CYCLING_TRACK = "cycling_track"
    EQUESTRIAN = "equestrian"
    ESPORTS_VENUE = "esports_venue"
    FLOORBALL_COURT = "floorball_court"
    FOOTBALL_FIELD = "football_field"
    FUTSAL_COURT = "futsal_court"
    GATEBALL_COURT = "gateball_court"
    GOLF = "golf"
    GYMNASIUM = "gymnasium"
    HANDBALL_COURT = "handball_court"
    HOCKEY_FIELD = "hockey_field"
    ICE_SKATING_RINK = "ice_skating_rink"
    INLINE_SKATING_RINK = "inline_skating_rink"
    JOGGING_TRACK = "jogging_track"
    MULTI_PURPOSE_HALL = "multi_purpose_hall"
    NETBALL_COURT = "netball_court"
    PADEL_COURT = "padel_court"
    PAINTBALL_FIELD = "paintball_field"
    PETANQUE_COURT = "petanque_court"
    PICKLEBALL_COURT = "pickleball_court"
    RUGBY_FIELD = "rugby_field"
    SEPAK_TAKRAW_COURT = "sepak_takraw_court"
    SHOOTING_RANGE = "shooting_range"
    SKATE_PARK = "skate_park"
    SKI_SLOPE = "ski_slope"
    SOFTBALL_BASEBALL_FIELD = "softball_baseball_field"
    SPORTS_HALL = "sports_hall"
    SQUASH_COURT = "squash_court"
    STADIUM = "stadium"
    STUDIO = "studio"
    SWIMMING_POOL = "swimming_pool"
    TABLE_TENNIS = "table_tennis"
    TCHOUKBALL_COURT = "tchoukball_court"
    TEAM_CHALLENGE = "team_challenge"
    TENNIS_COURT = "tennis_court"
    VOLLEYBALL_COURT = "volleyball_court"
    WATER_SOCCER = "water_soccer"
    WATER_SPORTS = "water_sports"
    OTHER = "other"


class BoundingBox(BaseModel):
    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float


class AmenityFeature(BaseModel):
    amenity_id: str
    name: str
    facility_family: str
    facility_type: str
    sports_subtype: str | None = None
    sports_subtypes: list[str] = []
    lat: float
    lon: float
    status: GeoLifecycleStatus
    render_state: GeoLifecycleStatus
    source_system: str
    source_reference: str


class AmenitiesResponse(BaseModel):
    as_of: date
    include_construction: bool
    bbox: BoundingBox | None
    items: list[AmenityFeature]
    total: int


class TransitSegmentFeature(BaseModel):
    segment_order: int
    start_lat: float
    start_lon: float
    end_lat: float
    end_lon: float
    path: list[list[float]] | None
    status: GeoLifecycleStatus
    render_state: GeoLifecycleStatus


class TransitLineMetadata(BaseModel):
    total_active_segments: int
    returned_segments: int
    truncated_by_bbox: bool


class TransitLineFeature(BaseModel):
    line_code: str
    name: str
    color_hex: str | None
    status: GeoLifecycleStatus
    render_state: GeoLifecycleStatus
    segments: list[TransitSegmentFeature]
    metadata: TransitLineMetadata


class TransitStationLineMembership(BaseModel):
    line_code: str
    line_name: str
    color_hex: str | None
    line_order: int | None
    is_interchange: bool


class TransitStationFeature(BaseModel):
    station_code: str
    name: str
    lat: float
    lon: float
    status: GeoLifecycleStatus
    render_state: GeoLifecycleStatus
    lines: list[TransitStationLineMembership]
    is_interchange: bool


class TransitOverlayResponse(BaseModel):
    as_of: date
    include_construction: bool
    bbox: BoundingBox | None
    lines: list[TransitLineFeature]
    stations: list[TransitStationFeature]
    total_lines: int
    total_stations: int


class ResidentialBuildingFeature(BaseModel):
    property_id: int
    canonical_name: str
    address: str | None = None
    lat: float
    lon: float
    district: int | None = None
    property_class: str | None = None
    tenure: str | None = None
    lease_commence_year: int | None = None
    lease_total_years: int | None = None


class ResidentialBuildingsResponse(BaseModel):
    bbox: BoundingBox | None
    items: list[ResidentialBuildingFeature]
    total: int


def _current_singapore_date() -> date:
    return datetime.now(_SINGAPORE_TIMEZONE).date()


def _resolve_as_of(as_of: date | None) -> date:
    return as_of or _current_singapore_date()


def _active_on(effective_from, effective_to, *, as_of: date):
    return and_(
        effective_from <= as_of,
        or_(effective_to.is_(None), effective_to > as_of),
    )


def _parse_bbox_or_none(bbox: str | None) -> BoundingBox | None:
    if bbox is None:
        return None

    raw_parts = [part.strip() for part in bbox.split(",")]
    if len(raw_parts) != 4:
        raise ApplicationQueryValidationError("bbox must be 'min_lon,min_lat,max_lon,max_lat'")

    try:
        min_lon, min_lat, max_lon, max_lat = (float(value) for value in raw_parts)
    except ValueError as exc:
        raise ApplicationQueryValidationError("bbox values must be numeric") from exc

    if min_lon >= max_lon or min_lat >= max_lat:
        raise ApplicationQueryValidationError("bbox min values must be less than max values")

    if not (-180 <= min_lon <= 180 and -180 <= max_lon <= 180):
        raise ApplicationQueryValidationError("bbox longitude values must be between -180 and 180")

    if not (-90 <= min_lat <= 90 and -90 <= max_lat <= 90):
        raise ApplicationQueryValidationError("bbox latitude values must be between -90 and 90")

    return BoundingBox(
        min_lon=min_lon,
        min_lat=min_lat,
        max_lon=max_lon,
        max_lat=max_lat,
    )


def _visible_statuses(include_construction: bool) -> tuple[GeoLifecycleStatus, ...]:
    if include_construction:
        return _CONSTRUCTION_VISIBLE_STATUSES
    return _DEFAULT_VISIBLE_STATUSES


def _extract_sports_subtype(
    source_payload: dict[str, object] | None,
) -> str | None:
    """Extract a validated sports subtype from a source payload dict."""
    if source_payload is None:
        return None
    raw_subtype = source_payload.get("sports_subtype")
    if isinstance(raw_subtype, str):
        normalized = raw_subtype.strip()
        if normalized and any(normalized == subtype.value for subtype in SportsSubtypeCode):
            return normalized
    return SportsSubtypeCode.OTHER.value


def _normalize_sports_subtype(
    facility_type_code: str,
    source_payload: dict[str, object] | None,
) -> str | None:
    if facility_type_code != FacilityTypeCode.SPORTS_FACILITY.value:
        return None
    return _extract_sports_subtype(source_payload)


@dataclass(frozen=True, slots=True)
class AmenitiesQuery:
    bbox: str | None = None
    facility_type: FacilityTypeCode | None = None
    sports_subtypes: tuple[SportsSubtypeCode, ...] = ()
    as_of: date | None = None
    include_construction: bool = False
    limit: int | None = None


@observed_application_query(
    "amenities",
    transaction_owner="caller",
    parameter_name="params",
    row_count=lambda result: result.total,
)
async def query_amenities(
    session: AsyncSession,
    params: AmenitiesQuery,
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> AmenitiesResponse:
    """Return map-ready amenity features within optional bounds and filters."""
    resolved_as_of = _resolve_as_of(params.as_of)
    bounds = _parse_bbox_or_none(params.bbox)
    visible_statuses = _visible_statuses(params.include_construction)
    if params.sports_subtypes and params.facility_type != FacilityTypeCode.SPORTS_FACILITY:
        raise ApplicationQueryValidationError(
            "sports_subtype filter requires facility_type=sports_facility"
        )

    stmt = (
        select(
            Amenity,
            FacilityType.code,
            FacilityFamily.code,
            AmenitySourceRef.source_payload,
        )
        .join(FacilityType, Amenity.facility_type_id == FacilityType.id)
        .join(FacilityFamily, FacilityType.facility_family_id == FacilityFamily.id)
        .outerjoin(
            AmenitySourceRef,
            and_(
                AmenitySourceRef.amenity_id == Amenity.id,
                AmenitySourceRef.source_system == Amenity.primary_source_system,
                AmenitySourceRef.source_reference == Amenity.primary_source_reference,
                AmenitySourceRef.status.in_(visible_statuses),
                _active_on(
                    AmenitySourceRef.effective_from,
                    AmenitySourceRef.effective_to,
                    as_of=resolved_as_of,
                ),
            ),
        )
        .where(
            Amenity.status.in_(visible_statuses),
            _active_on(
                Amenity.effective_from,
                Amenity.effective_to,
                as_of=resolved_as_of,
            ),
        )
        .order_by(Amenity.name.asc(), Amenity.amenity_id.asc())
    )

    if params.facility_type is not None:
        if params.facility_type == FacilityTypeCode.SCHOOL:
            stmt = stmt.where(FacilityFamily.code == params.facility_type.value)
        else:
            stmt = stmt.where(FacilityType.code == params.facility_type.value)

    if bounds is not None:
        stmt = stmt.where(
            Amenity.lon >= bounds.min_lon,
            Amenity.lon <= bounds.max_lon,
            Amenity.lat >= bounds.min_lat,
            Amenity.lat <= bounds.max_lat,
        )

    rows = (await session.execute(stmt)).all()

    # Build a map of amenity_id → all sports subtypes from every source ref.
    sports_subtypes_by_amenity: dict[int, list[str]] = {}
    sports_amenity_ids = [
        amenity.id
        for amenity, ft_code, _ff_code, _payload in rows
        if ft_code == FacilityTypeCode.SPORTS_FACILITY.value
    ]
    if sports_amenity_ids:
        ref_rows = (
            await session.execute(
                select(
                    AmenitySourceRef.amenity_id,
                    AmenitySourceRef.source_payload,
                ).where(
                    AmenitySourceRef.amenity_id.in_(sports_amenity_ids),
                    AmenitySourceRef.status.in_(visible_statuses),
                    _active_on(
                        AmenitySourceRef.effective_from,
                        AmenitySourceRef.effective_to,
                        as_of=resolved_as_of,
                    ),
                )
            )
        ).all()
        for ref_amenity_id, ref_payload in ref_rows:
            st = _extract_sports_subtype(ref_payload)
            if st is not None:
                sports_subtypes_by_amenity.setdefault(ref_amenity_id, []).append(st)
        # Deduplicate and sort each list.
        for aid in sports_subtypes_by_amenity:
            sports_subtypes_by_amenity[aid] = sorted(set(sports_subtypes_by_amenity[aid]))

    selected_sports_subtypes = (
        {subtype.value for subtype in params.sports_subtypes} if params.sports_subtypes else None
    )
    items: list[AmenityFeature] = []
    for amenity, facility_type_code, facility_family_code, source_payload in rows:
        resolved_sports_subtype = _normalize_sports_subtype(
            facility_type_code=facility_type_code,
            source_payload=source_payload,
        )
        all_subtypes = sports_subtypes_by_amenity.get(amenity.id, [])
        if not all_subtypes and resolved_sports_subtype is not None:
            all_subtypes = [resolved_sports_subtype]
        if selected_sports_subtypes is not None and not any(
            st in selected_sports_subtypes for st in all_subtypes
        ):
            continue
        items.append(
            AmenityFeature(
                amenity_id=amenity.amenity_id,
                name=amenity.name,
                facility_family=facility_family_code,
                facility_type=facility_type_code,
                sports_subtype=resolved_sports_subtype,
                sports_subtypes=all_subtypes,
                lat=amenity.lat,
                lon=amenity.lon,
                status=amenity.status,
                render_state=amenity.status,
                source_system=amenity.primary_source_system,
                source_reference=amenity.primary_source_reference,
            )
        )
    total = len(items)
    if params.limit is not None:
        items = items[: params.limit]
    return AmenitiesResponse(
        as_of=resolved_as_of,
        include_construction=params.include_construction,
        bbox=bounds,
        items=items,
        total=total,
    )


@dataclass(frozen=True, slots=True)
class TransitOverlayQuery:
    bbox: str | None = None
    as_of: date | None = None
    include_construction: bool = False


@observed_application_query(
    "transit_overlay",
    transaction_owner="caller",
    parameter_name="params",
    row_count=lambda result: result.total_stations,
)
async def query_transit_overlay(
    session: AsyncSession,
    params: TransitOverlayQuery,
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> TransitOverlayResponse:
    """Return line + station overlay payloads for map rendering."""
    resolved_as_of = _resolve_as_of(params.as_of)
    bounds = _parse_bbox_or_none(params.bbox)
    visible_statuses = _visible_statuses(params.include_construction)

    line_stmt = (
        select(RailLine)
        .where(
            RailLine.status.in_(visible_statuses),
            _active_on(
                RailLine.effective_from,
                RailLine.effective_to,
                as_of=resolved_as_of,
            ),
        )
        .order_by(RailLine.line_code.asc())
    )
    lines = (await session.execute(line_stmt)).scalars().all()
    if not lines:
        return TransitOverlayResponse(
            as_of=resolved_as_of,
            include_construction=params.include_construction,
            bbox=bounds,
            lines=[],
            stations=[],
            total_lines=0,
            total_stations=0,
        )

    line_ids = [line.id for line in lines]

    segment_totals_stmt = (
        select(
            RailLineSegment.rail_line_id,
            func.count(RailLineSegment.id),
        )
        .where(
            RailLineSegment.rail_line_id.in_(line_ids),
            RailLineSegment.status.in_(visible_statuses),
            _active_on(
                RailLineSegment.effective_from,
                RailLineSegment.effective_to,
                as_of=resolved_as_of,
            ),
        )
        .group_by(RailLineSegment.rail_line_id)
    )
    segment_totals_rows = (await session.execute(segment_totals_stmt)).all()
    total_segments_by_line = {
        int(rail_line_id): int(segment_count) for rail_line_id, segment_count in segment_totals_rows
    }

    segment_stmt = (
        select(RailLineSegment)
        .where(
            RailLineSegment.rail_line_id.in_(line_ids),
            RailLineSegment.status.in_(visible_statuses),
            _active_on(
                RailLineSegment.effective_from,
                RailLineSegment.effective_to,
                as_of=resolved_as_of,
            ),
        )
        .order_by(
            RailLineSegment.rail_line_id.asc(),
            RailLineSegment.segment_order.asc(),
        )
    )
    if bounds is not None:
        segment_stmt = segment_stmt.where(
            RailLineSegment.max_lon >= bounds.min_lon,
            RailLineSegment.min_lon <= bounds.max_lon,
            RailLineSegment.max_lat >= bounds.min_lat,
            RailLineSegment.min_lat <= bounds.max_lat,
        )
    segments = (await session.execute(segment_stmt)).scalars().all()
    segments_by_line: dict[int, list[RailLineSegment]] = defaultdict(list)
    for segment in segments:
        segments_by_line[segment.rail_line_id].append(segment)

    station_stmt = (
        select(RailStation)
        .where(
            RailStation.status.in_(visible_statuses),
            _active_on(
                RailStation.effective_from,
                RailStation.effective_to,
                as_of=resolved_as_of,
            ),
        )
        .order_by(RailStation.name.asc())
    )
    if bounds is not None:
        station_stmt = station_stmt.where(
            RailStation.lon >= bounds.min_lon,
            RailStation.lon <= bounds.max_lon,
            RailStation.lat >= bounds.min_lat,
            RailStation.lat <= bounds.max_lat,
        )
    stations = (await session.execute(station_stmt)).scalars().all()
    station_ids = [station.id for station in stations]

    memberships_by_station: dict[int, list[TransitStationLineMembership]] = defaultdict(list)
    line_ids_from_station_memberships: set[int] = set()
    if station_ids:
        station_link_stmt = (
            select(RailStationLine, RailLine)
            .join(RailLine, RailStationLine.rail_line_id == RailLine.id)
            .where(
                RailStationLine.rail_station_id.in_(station_ids),
                RailStationLine.status.in_(visible_statuses),
                _active_on(
                    RailStationLine.effective_from,
                    RailStationLine.effective_to,
                    as_of=resolved_as_of,
                ),
                RailLine.status.in_(visible_statuses),
                _active_on(
                    RailLine.effective_from,
                    RailLine.effective_to,
                    as_of=resolved_as_of,
                ),
            )
            .order_by(
                RailStationLine.rail_station_id.asc(),
                func.coalesce(RailStationLine.line_order, 1_000_000).asc(),
                RailLine.line_code.asc(),
            )
        )
        station_link_rows = (await session.execute(station_link_stmt)).all()
        for station_line, line in station_link_rows:
            memberships_by_station[station_line.rail_station_id].append(
                TransitStationLineMembership(
                    line_code=line.line_code,
                    line_name=line.name,
                    color_hex=line.color_hex,
                    line_order=station_line.line_order,
                    is_interchange=station_line.is_interchange,
                )
            )
            line_ids_from_station_memberships.add(line.id)

    if bounds is None:
        visible_line_ids = set(line_ids)
    else:
        visible_line_ids = set(segments_by_line) | line_ids_from_station_memberships

    line_features: list[TransitLineFeature] = []
    for line in lines:
        if line.id not in visible_line_ids:
            continue

        line_segments = [
            TransitSegmentFeature(
                segment_order=segment.segment_order,
                start_lat=segment.start_lat,
                start_lon=segment.start_lon,
                end_lat=segment.end_lat,
                end_lon=segment.end_lon,
                path=segment.path_json,
                status=segment.status,
                render_state=segment.status,
            )
            for segment in segments_by_line.get(line.id, [])
        ]

        total_active_segments = total_segments_by_line.get(line.id, 0)
        returned_segments = len(line_segments)
        line_features.append(
            TransitLineFeature(
                line_code=line.line_code,
                name=line.name,
                color_hex=line.color_hex,
                status=line.status,
                render_state=line.status,
                segments=line_segments,
                metadata=TransitLineMetadata(
                    total_active_segments=total_active_segments,
                    returned_segments=returned_segments,
                    truncated_by_bbox=(
                        bounds is not None and returned_segments < total_active_segments
                    ),
                ),
            )
        )

    station_features: list[TransitStationFeature] = []
    for station in stations:
        memberships = memberships_by_station.get(station.id, [])
        station_features.append(
            TransitStationFeature(
                station_code=station.station_code,
                name=station.name,
                lat=station.lat,
                lon=station.lon,
                status=station.status,
                render_state=station.status,
                lines=memberships,
                is_interchange=(
                    len(memberships) > 1
                    or any(membership.is_interchange for membership in memberships)
                ),
            )
        )

    return TransitOverlayResponse(
        as_of=resolved_as_of,
        include_construction=params.include_construction,
        bbox=bounds,
        lines=line_features,
        stations=station_features,
        total_lines=len(line_features),
        total_stations=len(station_features),
    )


# ---------------------------------------------------------------------------
# Neighborhood score endpoint
# ---------------------------------------------------------------------------

_SCORING_CONFIG_PATH = Path(__file__).resolve().parents[4] / "config" / "scoring.yaml"


def _load_scoring_config() -> dict:
    """Load scoring configuration from ``config/scoring.yaml``."""
    with open(_SCORING_CONFIG_PATH) as f:
        return yaml.safe_load(f)


class AmenityContributionResponse(BaseModel):
    """Contribution of one amenity to the neighborhood score."""

    amenity_id: str
    facility_type: str
    facility_family: str
    status: str
    distance_m: float
    score: float
    rank_within_type: int


class NeighborhoodScoreResponse(BaseModel):
    """Neighborhood amenity score result for a given coordinate."""

    as_of: date
    mode: str
    lat: float
    lon: float
    total_score: float
    family_scores: dict[str, float]
    type_scores: dict[str, float]
    contributions: list[AmenityContributionResponse]


def _contribution_response(c: AmenityContribution) -> AmenityContributionResponse:
    return AmenityContributionResponse(
        amenity_id=c.amenity_id,
        facility_type=c.facility_type,
        facility_family=c.facility_family,
        status=c.status,
        distance_m=c.distance_m,
        score=c.score,
        rank_within_type=c.rank_within_type,
    )


def _score_response(
    result: AmenityScoreResult,
    *,
    lat: float,
    lon: float,
) -> NeighborhoodScoreResponse:
    return NeighborhoodScoreResponse(
        as_of=result.as_of,
        mode=result.mode,
        lat=lat,
        lon=lon,
        total_score=result.total_score,
        family_scores=result.family_scores,
        type_scores=result.type_scores,
        contributions=[_contribution_response(c) for c in result.contributions],
    )


@dataclass(frozen=True, slots=True)
class NeighborhoodScoreQuery:
    lat: float
    lon: float
    as_of: date | None = None
    mode: str | None = None


@observed_application_query(
    "neighborhood_score",
    transaction_owner="caller",
    parameter_name="params",
    row_count=lambda _result: 1,
)
async def query_neighborhood_score(
    session: AsyncSession,
    params: NeighborhoodScoreQuery,
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> NeighborhoodScoreResponse:
    """Compute canonical neighborhood amenity score for a given location.

    Reads canonical amenity records from the geodata schema and computes a
    weighted proximity score using configured family/type weights from
    ``config/scoring.yaml``. Respects as-of filtering and construction-mode
    controls.
    """
    if not (-90.0 <= params.lat <= 90.0):
        raise ApplicationQueryValidationError("lat must be between -90 and 90")
    if not (-180.0 <= params.lon <= 180.0):
        raise ApplicationQueryValidationError("lon must be between -180 and 180")

    scoring_config = _load_scoring_config()
    resolved_as_of = _resolve_as_of(params.as_of)
    result = await compute_neighborhood_amenity_score(
        session,
        listing_lat=params.lat,
        listing_lon=params.lon,
        scoring_config=scoring_config,
        as_of=resolved_as_of,
        mode=params.mode,
    )
    return _score_response(result, lat=params.lat, lon=params.lon)


@dataclass(frozen=True, slots=True)
class ResidentialBuildingsQuery:
    bbox: str | None = None
    property_class: str | None = None
    limit: int | None = None


@observed_application_query(
    "residential_buildings",
    transaction_owner="caller",
    parameter_name="params",
    row_count=lambda result: result.total,
)
async def query_residential_buildings(
    session: AsyncSession,
    params: ResidentialBuildingsQuery,
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> ResidentialBuildingsResponse:
    """Return canonical property catalog entries with coordinates for map display.

    Unlike listing-derived markers, these are stable canonical buildings
    independent of listing mode (rent/buy).
    """
    bounds = _parse_bbox_or_none(params.bbox)

    # Select only the columns we need to avoid eager-loading relationships.
    stmt = select(
        Property.id,
        Property.canonical_name,
        Property.address,
        Property.lat,
        Property.lon,
        Property.district,
        Property.property_class,
        Property.tenure,
        Property.lease_commence_year,
        Property.lease_total_years,
    ).where(
        Property.lat.is_not(None),
        Property.lon.is_not(None),
    )

    if params.property_class is not None:
        stmt = stmt.where(Property.property_class == params.property_class)

    if bounds is not None:
        stmt = stmt.where(
            Property.lon >= bounds.min_lon,
            Property.lon <= bounds.max_lon,
            Property.lat >= bounds.min_lat,
            Property.lat <= bounds.max_lat,
        )

    stmt = stmt.order_by(Property.canonical_name, Property.id)
    rows = (await session.execute(stmt)).all()

    items = [
        ResidentialBuildingFeature(
            property_id=row.id,
            canonical_name=row.canonical_name,
            address=row.address,
            lat=row.lat,
            lon=row.lon,
            district=row.district,
            property_class=row.property_class,
            tenure=row.tenure,
            lease_commence_year=row.lease_commence_year,
            lease_total_years=row.lease_total_years,
        )
        for row in rows
    ]

    total = len(items)
    if params.limit is not None:
        items = items[: params.limit]
    return ResidentialBuildingsResponse(
        bbox=bounds,
        items=items,
        total=total,
    )


# ---------------------------------------------------------------------------
# Road overlay endpoint
# ---------------------------------------------------------------------------


class RoadLineSegmentResponse(BaseModel):
    """A single road polyline segment with geometry and lifecycle state."""

    road_line_id: int
    segment_order: int
    start_lat: float
    start_lon: float
    end_lat: float
    end_lon: float
    path: list[list[float]] | None
    status: GeoLifecycleStatus
    render_state: GeoLifecycleStatus


class RoadLineResponse(BaseModel):
    """A named road (expressway or major road) with its lifecycle and styling."""

    id: int
    road_code: str
    name: str
    road_class: RoadClassEnum
    color_hex: str | None
    status: GeoLifecycleStatus
    render_state: GeoLifecycleStatus


class RoadOverlayResponse(BaseModel):
    """Road overlay payload containing lines and segments for map rendering."""

    as_of: date
    include_construction: bool
    bbox: BoundingBox | None
    lines: list[RoadLineResponse]
    segments: list[RoadLineSegmentResponse]
    total_lines: int
    total_segments: int


@dataclass(frozen=True, slots=True)
class RoadOverlayQuery:
    bbox: str | None = None
    road_class: RoadClassEnum | None = None
    as_of: date | None = None
    include_construction: bool = False


@observed_application_query(
    "road_overlay",
    transaction_owner="caller",
    parameter_name="params",
    row_count=lambda result: result.total_lines,
)
async def query_road_overlay(
    session: AsyncSession,
    params: RoadOverlayQuery,
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> RoadOverlayResponse:
    """Return road line and segment overlay payloads for map rendering.

    Accepts optional bbox, road_class, as_of, and include_construction filters.
    Segments are filtered to those whose bounding boxes intersect the requested
    map bounds. Lines are included when they have at least one visible segment
    (or when no bbox is specified).
    """
    resolved_as_of = _resolve_as_of(params.as_of)
    bounds = _parse_bbox_or_none(params.bbox)
    visible_statuses = _visible_statuses(params.include_construction)

    line_stmt = (
        select(RoadLine)
        .where(
            RoadLine.status.in_(visible_statuses),
            _active_on(
                RoadLine.effective_from,
                RoadLine.effective_to,
                as_of=resolved_as_of,
            ),
        )
        .order_by(RoadLine.road_code.asc())
    )
    if params.road_class is not None:
        line_stmt = line_stmt.where(RoadLine.road_class == params.road_class)

    lines = (await session.execute(line_stmt)).scalars().all()
    if not lines:
        return RoadOverlayResponse(
            as_of=resolved_as_of,
            include_construction=params.include_construction,
            bbox=bounds,
            lines=[],
            segments=[],
            total_lines=0,
            total_segments=0,
        )

    line_ids = [line.id for line in lines]

    segment_stmt = (
        select(RoadLineSegment)
        .where(
            RoadLineSegment.road_line_id.in_(line_ids),
            RoadLineSegment.status.in_(visible_statuses),
            _active_on(
                RoadLineSegment.effective_from,
                RoadLineSegment.effective_to,
                as_of=resolved_as_of,
            ),
        )
        .order_by(
            RoadLineSegment.road_line_id.asc(),
            RoadLineSegment.segment_order.asc(),
        )
    )
    if bounds is not None:
        segment_stmt = segment_stmt.where(
            RoadLineSegment.max_lon >= bounds.min_lon,
            RoadLineSegment.min_lon <= bounds.max_lon,
            RoadLineSegment.max_lat >= bounds.min_lat,
            RoadLineSegment.min_lat <= bounds.max_lat,
        )

    segments = (await session.execute(segment_stmt)).scalars().all()

    # When bbox is specified, only return lines that have at least one segment
    # within the bbox.
    if bounds is not None:
        visible_line_ids = {segment.road_line_id for segment in segments}
    else:
        visible_line_ids = set(line_ids)

    line_responses = [
        RoadLineResponse(
            id=line.id,
            road_code=line.road_code,
            name=line.name,
            road_class=line.road_class,
            color_hex=line.color_hex,
            status=line.status,
            render_state=line.status,
        )
        for line in lines
        if line.id in visible_line_ids
    ]

    segment_responses = [
        RoadLineSegmentResponse(
            road_line_id=segment.road_line_id,
            segment_order=segment.segment_order,
            start_lat=segment.start_lat,
            start_lon=segment.start_lon,
            end_lat=segment.end_lat,
            end_lon=segment.end_lon,
            path=segment.path_json,
            status=segment.status,
            render_state=segment.status,
        )
        for segment in segments
    ]

    return RoadOverlayResponse(
        as_of=resolved_as_of,
        include_construction=params.include_construction,
        bbox=bounds,
        lines=line_responses,
        segments=segment_responses,
        total_lines=len(line_responses),
        total_segments=len(segment_responses),
    )
