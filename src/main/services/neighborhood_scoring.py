"""Neighborhood amenity scoring from canonical geodata entities.

This module reads canonical amenity records from the geodata schema
(`amenities` + `facility_types`) and computes weighted proximity scores.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from math import asin, cos, radians, sin, sqrt
from typing import Any

from sqlalchemy import column, or_, select, table
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from main.config.logging import get_logger

logger = get_logger(__name__)

FACILITY_TYPE_TO_FAMILY: dict[str, str] = {
    "train_station": "transport",
    "bus_stop": "transport",
    "hawker_centre": "food_retail",
    "supermarket": "food_retail",
    "shopping_mall": "food_retail",
}

_SUPPORTED_STATUSES: tuple[str, ...] = (
    "operational",
    "under_construction",
    "planned",
    "closed",
)
_DEFAULT_VISIBLE_STATUSES_BY_MODE: dict[str, tuple[str, ...]] = {
    "operational_only": ("operational",),
    "include_construction": ("operational", "under_construction", "planned"),
}
_DEFAULT_FAMILY_WEIGHTS: dict[str, float] = {
    "transport": 1.0,
    "food_retail": 1.0,
}
_DEFAULT_TYPE_WEIGHTS: dict[str, float] = {
    "train_station": 1.0,
    "bus_stop": 0.7,
    "hawker_centre": 0.8,
    "supermarket": 0.8,
    "shopping_mall": 0.6,
}
_DEFAULT_MAX_COUNT_BY_TYPE: dict[str, int] = {
    "train_station": 3,
    "bus_stop": 6,
    "hawker_centre": 3,
    "supermarket": 3,
    "shopping_mall": 2,
}
_DEFAULT_RADIUS_M_BY_TYPE: dict[str, float] = {
    "train_station": 1500.0,
    "bus_stop": 900.0,
    "hawker_centre": 1200.0,
    "supermarket": 1200.0,
    "shopping_mall": 1500.0,
}
_DEFAULT_DIMINISHING_RETURNS_BY_TYPE: dict[str, float] = {
    "train_station": 0.7,
    "bus_stop": 0.55,
    "hawker_centre": 0.7,
    "supermarket": 0.7,
    "shopping_mall": 0.7,
}

_AMENITIES = table(
    "amenities",
    column("amenity_id"),
    column("facility_type_id"),
    column("lat"),
    column("lon"),
    column("status"),
    column("effective_from"),
    column("effective_to"),
)
_FACILITY_TYPES = table(
    "facility_types",
    column("id"),
    column("code"),
)
_SINGAPORE_UTC_OFFSET = timedelta(hours=8)


@dataclass(frozen=True, slots=True)
class NeighborhoodAmenityScoringConfig:
    mode: str
    visible_statuses: tuple[str, ...]
    family_weights: dict[str, float]
    type_weights: dict[str, float]
    max_count_by_type: dict[str, int]
    radius_m_by_type: dict[str, float]
    diminishing_returns_by_type: dict[str, float]


@dataclass(frozen=True, slots=True)
class AmenityCandidate:
    amenity_id: str
    facility_type: str
    status: str
    lat: float
    lon: float
    distance_m: float


@dataclass(frozen=True, slots=True)
class AmenityContribution:
    amenity_id: str
    facility_type: str
    facility_family: str
    status: str
    distance_m: float
    score: float
    rank_within_type: int


@dataclass(frozen=True, slots=True)
class AmenityScoreResult:
    as_of: date
    mode: str
    total_score: float
    family_scores: dict[str, float]
    type_scores: dict[str, float]
    contributions: list[AmenityContribution]


def _current_singapore_date() -> date:
    return (datetime.now(UTC) + _SINGAPORE_UTC_OFFSET).date()


def _read_float_map(
    raw: Any,
    *,
    defaults: Mapping[str, float],
    minimum: float = 0.0,
) -> dict[str, float]:
    values = dict(defaults)
    if not isinstance(raw, Mapping):
        return values

    for key, default in defaults.items():
        raw_value = raw.get(key, default)
        try:
            parsed = float(raw_value)
        except (TypeError, ValueError):
            continue
        if parsed < minimum:
            continue
        values[key] = parsed
    return values


def _read_int_map(
    raw: Any,
    *,
    defaults: Mapping[str, int],
    minimum: int = 1,
) -> dict[str, int]:
    values = dict(defaults)
    if not isinstance(raw, Mapping):
        return values

    for key, default in defaults.items():
        raw_value = raw.get(key, default)
        try:
            parsed = int(raw_value)
        except (TypeError, ValueError):
            continue
        if parsed < minimum:
            continue
        values[key] = parsed
    return values


def _resolve_visible_statuses(mode_name: str, modes_raw: Any) -> tuple[str, ...]:
    mode_config: Mapping[str, Any]
    if isinstance(modes_raw, Mapping) and isinstance(modes_raw.get(mode_name), Mapping):
        mode_config = modes_raw[mode_name]
    else:
        mode_config = {}

    raw_statuses = mode_config.get("include_statuses")
    if isinstance(raw_statuses, Sequence) and not isinstance(raw_statuses, str):
        normalized = tuple(
            str(status).strip().lower()
            for status in raw_statuses
            if str(status).strip().lower() in _SUPPORTED_STATUSES
        )
        if normalized:
            return normalized

    include_construction = bool(mode_config.get("include_construction"))
    if include_construction:
        return _DEFAULT_VISIBLE_STATUSES_BY_MODE["include_construction"]
    return _DEFAULT_VISIBLE_STATUSES_BY_MODE.get(
        mode_name,
        _DEFAULT_VISIBLE_STATUSES_BY_MODE["operational_only"],
    )


def load_neighborhood_amenity_scoring_config(
    scoring_config: Mapping[str, Any],
    *,
    mode: str | None = None,
) -> NeighborhoodAmenityScoringConfig:
    section_raw = scoring_config.get("neighborhood_amenity_scoring", {})
    section = section_raw if isinstance(section_raw, Mapping) else {}

    default_mode = str(section.get("default_mode", "operational_only"))
    mode_name = mode or default_mode
    visible_statuses = _resolve_visible_statuses(mode_name, section.get("modes"))

    family_weights = _read_float_map(
        section.get("family_weights"),
        defaults=_DEFAULT_FAMILY_WEIGHTS,
    )
    type_weights = _read_float_map(
        section.get("type_weights"),
        defaults=_DEFAULT_TYPE_WEIGHTS,
    )
    max_count_by_type = _read_int_map(
        section.get("max_count_by_type"),
        defaults=_DEFAULT_MAX_COUNT_BY_TYPE,
        minimum=1,
    )
    radius_m_by_type = _read_float_map(
        section.get("radius_m_by_type"),
        defaults=_DEFAULT_RADIUS_M_BY_TYPE,
        minimum=1.0,
    )
    diminishing_returns_by_type = _read_float_map(
        section.get("diminishing_returns_by_type"),
        defaults=_DEFAULT_DIMINISHING_RETURNS_BY_TYPE,
        minimum=0.0,
    )
    for facility_type, value in diminishing_returns_by_type.items():
        diminishing_returns_by_type[facility_type] = min(value, 1.0)

    return NeighborhoodAmenityScoringConfig(
        mode=mode_name,
        visible_statuses=visible_statuses,
        family_weights=family_weights,
        type_weights=type_weights,
        max_count_by_type=max_count_by_type,
        radius_m_by_type=radius_m_by_type,
        diminishing_returns_by_type=diminishing_returns_by_type,
    )


def _bounding_box(
    *,
    listing_lat: float,
    listing_lon: float,
    radius_m: float,
) -> tuple[float, float, float, float]:
    lat_delta = radius_m / 111_320.0
    lon_scale = max(cos(radians(listing_lat)), 1e-6)
    lon_delta = radius_m / (111_320.0 * lon_scale)
    return (
        listing_lat - lat_delta,
        listing_lat + lat_delta,
        listing_lon - lon_delta,
        listing_lon + lon_delta,
    )


def build_canonical_amenity_query(
    *,
    listing_lat: float,
    listing_lon: float,
    as_of: date,
    facility_types: Sequence[str],
    visible_statuses: Sequence[str],
    max_radius_m: float,
) -> Select[Any]:
    min_lat, max_lat, min_lon, max_lon = _bounding_box(
        listing_lat=listing_lat,
        listing_lon=listing_lon,
        radius_m=max_radius_m,
    )

    return (
        select(
            _AMENITIES.c.amenity_id.label("amenity_id"),
            _FACILITY_TYPES.c.code.label("facility_type"),
            _AMENITIES.c.lat.label("lat"),
            _AMENITIES.c.lon.label("lon"),
            _AMENITIES.c.status.label("status"),
        )
        .select_from(
            _AMENITIES.join(
                _FACILITY_TYPES,
                _AMENITIES.c.facility_type_id == _FACILITY_TYPES.c.id,
            )
        )
        .where(
            _FACILITY_TYPES.c.code.in_(tuple(facility_types)),
            _AMENITIES.c.status.in_(tuple(visible_statuses)),
            _AMENITIES.c.effective_from <= as_of,
            or_(_AMENITIES.c.effective_to.is_(None), _AMENITIES.c.effective_to > as_of),
            _AMENITIES.c.lat >= min_lat,
            _AMENITIES.c.lat <= max_lat,
            _AMENITIES.c.lon >= min_lon,
            _AMENITIES.c.lon <= max_lon,
        )
        .order_by(_FACILITY_TYPES.c.code.asc(), _AMENITIES.c.amenity_id.asc())
    )


def is_active_for_as_of(
    *,
    effective_from: date,
    effective_to: date | None,
    as_of: date,
) -> bool:
    """Match canonical amenity valid-window semantics used by scoring queries."""
    if effective_from > as_of:
        return False
    if effective_to is None:
        return True
    return effective_to > as_of


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the great-circle distance in meters."""
    lat1_rad = radians(lat1)
    lon1_rad = radians(lon1)
    lat2_rad = radians(lat2)
    lon2_rad = radians(lon2)

    delta_lat = lat2_rad - lat1_rad
    delta_lon = lon2_rad - lon1_rad
    a = (
        sin(delta_lat / 2) ** 2
        + cos(lat1_rad) * cos(lat2_rad) * sin(delta_lon / 2) ** 2
    )
    c = 2 * asin(min(1.0, sqrt(a)))
    return 6_371_000.0 * c


async def fetch_canonical_amenity_candidates(
    session: AsyncSession,
    *,
    listing_lat: float,
    listing_lon: float,
    as_of: date,
    config: NeighborhoodAmenityScoringConfig,
) -> list[AmenityCandidate]:
    facility_types = tuple(
        facility_type
        for facility_type in FACILITY_TYPE_TO_FAMILY
        if config.type_weights.get(facility_type, 0.0) > 0
    )
    if not facility_types:
        return []

    max_radius_m = max(config.radius_m_by_type.values())
    stmt = build_canonical_amenity_query(
        listing_lat=listing_lat,
        listing_lon=listing_lon,
        as_of=as_of,
        facility_types=facility_types,
        visible_statuses=config.visible_statuses,
        max_radius_m=max_radius_m,
    )
    rows = (await session.execute(stmt)).mappings().all()

    candidates: list[AmenityCandidate] = []
    for row in rows:
        facility_type = str(row["facility_type"])
        if facility_type not in FACILITY_TYPE_TO_FAMILY:
            continue

        candidate_lat = float(row["lat"])
        candidate_lon = float(row["lon"])
        distance_m = haversine_distance_m(
            listing_lat,
            listing_lon,
            candidate_lat,
            candidate_lon,
        )
        if distance_m > config.radius_m_by_type[facility_type]:
            continue

        candidates.append(
            AmenityCandidate(
                amenity_id=str(row["amenity_id"]),
                facility_type=facility_type,
                status=str(row["status"]),
                lat=candidate_lat,
                lon=candidate_lon,
                distance_m=distance_m,
            )
        )

    logger.debug(
        "canonical_amenity_candidates_loaded",
        count=len(candidates),
        as_of=as_of.isoformat(),
        mode=config.mode,
    )
    return candidates


def score_canonical_amenity_candidates(
    candidates: Sequence[AmenityCandidate],
    *,
    as_of: date,
    config: NeighborhoodAmenityScoringConfig,
) -> AmenityScoreResult:
    family_scores = {
        family: 0.0
        for family in set(FACILITY_TYPE_TO_FAMILY.values())
    }
    type_scores = {
        facility_type: 0.0
        for facility_type in FACILITY_TYPE_TO_FAMILY
    }
    grouped: dict[str, list[AmenityCandidate]] = defaultdict(list)
    for candidate in candidates:
        grouped[candidate.facility_type].append(candidate)

    contributions: list[AmenityContribution] = []
    for facility_type, typed_candidates in grouped.items():
        if facility_type not in FACILITY_TYPE_TO_FAMILY:
            continue

        facility_family = FACILITY_TYPE_TO_FAMILY[facility_type]
        family_weight = config.family_weights.get(facility_family, 0.0)
        type_weight = config.type_weights.get(facility_type, 0.0)
        radius_m = config.radius_m_by_type.get(facility_type, 0.0)
        if family_weight <= 0 or type_weight <= 0 or radius_m <= 0:
            continue

        limit = config.max_count_by_type.get(facility_type, 1)
        diminishing = config.diminishing_returns_by_type.get(facility_type, 1.0)
        ordered = sorted(typed_candidates, key=lambda row: row.distance_m)
        for rank, candidate in enumerate(ordered[:limit], start=1):
            proximity = max(0.0, 1.0 - (candidate.distance_m / radius_m))
            contribution_score = (
                family_weight
                * type_weight
                * proximity
                * (diminishing ** (rank - 1))
            )
            if contribution_score <= 0:
                continue

            family_scores[facility_family] += contribution_score
            type_scores[facility_type] += contribution_score
            contributions.append(
                AmenityContribution(
                    amenity_id=candidate.amenity_id,
                    facility_type=facility_type,
                    facility_family=facility_family,
                    status=candidate.status,
                    distance_m=candidate.distance_m,
                    score=contribution_score,
                    rank_within_type=rank,
                )
            )

    contributions.sort(key=lambda row: (-row.score, row.distance_m, row.amenity_id))
    total_score = sum(type_scores.values())
    return AmenityScoreResult(
        as_of=as_of,
        mode=config.mode,
        total_score=total_score,
        family_scores=family_scores,
        type_scores=type_scores,
        contributions=contributions,
    )


async def compute_neighborhood_amenity_score(
    session: AsyncSession,
    *,
    listing_lat: float,
    listing_lon: float,
    scoring_config: Mapping[str, Any],
    as_of: date | None = None,
    mode: str | None = None,
) -> AmenityScoreResult:
    """Compute canonical amenity score for a listing location."""
    resolved_as_of = as_of or _current_singapore_date()
    config = load_neighborhood_amenity_scoring_config(
        scoring_config,
        mode=mode,
    )
    candidates = await fetch_canonical_amenity_candidates(
        session,
        listing_lat=listing_lat,
        listing_lon=listing_lon,
        as_of=resolved_as_of,
        config=config,
    )
    result = score_canonical_amenity_candidates(
        candidates,
        as_of=resolved_as_of,
        config=config,
    )
    logger.info(
        "canonical_amenity_score_computed",
        as_of=resolved_as_of.isoformat(),
        mode=config.mode,
        candidate_count=len(candidates),
        contribution_count=len(result.contributions),
        total_score=result.total_score,
    )
    return result
