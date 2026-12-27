"""Precompute accessibility scores for heatmap metric consumption."""

from __future__ import annotations

import calendar
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from statistics import median
from typing import Any, NamedTuple

import numpy as np
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from main.config.logging import get_logger
from main.models.accessibility_weights import AccessibilityWeightProfile
from main.models.geodata import (
    Amenity,
    FacilityFamily,
    FacilityType,
    GeoLifecycleStatus,
    RailLine,
    RailStation,
    RailStationLine,
    RoadLine,
    RoadLineSegment,
)
from main.models.heatmap_accessibility import (
    HeatmapAccessibilityRun,
    HeatmapAccessibilityScore,
)
from main.models.property import Property
from main.models.transaction import Transaction
from main.services.neighborhood_scoring import haversine_distance_m

logger = get_logger(__name__)

_SINGAPORE_UTC_OFFSET = timedelta(hours=8)
_OPERATIONAL_STATUS = GeoLifecycleStatus.OPERATIONAL.value

# Signal key for value-for-money: inverse PSF percentile within sqft bucket.
_VALUE_FOR_MONEY_SIGNAL_KEY = "value_for_money"

# Sqft bucket boundaries for value-for-money grouping.
_SQFT_BUCKET_BOUNDARIES = [500.0, 750.0, 1000.0, 1250.0, 1500.0, 2000.0]

# Signal key for centrality: proximity to CBD (Shenton Way).
_CENTRALITY_SIGNAL_KEY = "centrality"
_CBD_LAT = 1.2762  # Shenton Way
_CBD_LON = 103.8508
_CENTRALITY_RADIUS_M = 12000.0  # 12km — covers most of Singapore from CBD

# Regional affinity signals — proximity to regional hubs.
_REGIONAL_RADIUS_M = 25000.0  # 25km — covers most of Singapore for smooth gradient

_REGIONAL_SIGNALS: list[tuple[str, list[tuple[float, float]]]] = [
    # Northerners: proximity to Woodlands
    ("northerner", [(1.4362, 103.7865)]),
    # Malaysians: proximity to Woodlands or Tuas checkpoints (best of two)
    ("malaysian", [(1.4475, 103.7713), (1.3222, 103.6386)]),
    # Westerners: proximity to Choa Chu Kang
    ("westerner", [(1.3853, 103.7445)]),
    # Easties: proximity to Tampines
    ("eastie", [(1.3531, 103.9454)]),
    # Northeasters: proximity to Hougang
    ("northeaster", [(1.3713, 103.8925)]),
]

# Legacy fixed-weight constants (kept for backward compatibility and fingerprinting).
_DEFAULT_TRAIN_WEIGHT = 0.5
_DEFAULT_BUS_WEIGHT = 0.3
_DEFAULT_FACILITIES_WEIGHT = 0.2
_DEFAULT_TRAIN_RADIUS_M = 1500.0
_DEFAULT_BUS_RADIUS_M = 900.0
_DEFAULT_FACILITIES_RADIUS_M = 1200.0

_BUS_FACILITY_CODE = "bus_stop"
_EXCLUDED_FACILITY_CODES_FOR_FACILITIES = {_BUS_FACILITY_CODE}

# Default per-family radius for proximity signal computation (metres).
_DEFAULT_FAMILY_RADIUS_M = 2500.0

# Expressway proximity signal — nearest expressway segment distance.
_EXPRESSWAY_SIGNAL_KEY = "expressway"
_EXPRESSWAY_RADIUS_M = 3000.0  # 3km — expressway access valued at driving distance

# Train-family multi-line bonus tuning.
# Composite formula:
#   score = min(1, s1 + bonus_weight * (s2 + decay*s3 + decay^2*s4 + ...))
# where s1 >= s2 >= ... are per-line proximity signals in [0, 1].
_TRAIN_MULTILINE_BONUS_WEIGHT = 0.3
_TRAIN_MULTILINE_DECAY = 0.6
_TRAIN_MULTILINE_RADIUS_M = _DEFAULT_FAMILY_RADIUS_M


@dataclass(frozen=True, slots=True)
class HeatmapAccessibilityConfig:
    train_weight: float
    bus_weight: float
    facilities_weight: float
    train_radius_m: float
    bus_radius_m: float
    facilities_radius_m: float
    train_multiline_bonus_weight: float
    train_multiline_decay: float
    train_multiline_radius_m: float

    @property
    def total_weight(self) -> float:
        return self.train_weight + self.bus_weight + self.facilities_weight


@dataclass(frozen=True, slots=True)
class HeatmapAccessibilityPrecomputeResult:
    run_id: int
    inputs_fingerprint: str
    score_count: int
    reused_existing_run: bool


def _current_singapore_date() -> date:
    return (datetime.now(UTC) + _SINGAPORE_UTC_OFFSET).date()


def _read_float(raw: Any, *, default: float, minimum: float = 0.0) -> float:
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        return default
    if parsed < minimum:
        return default
    return parsed


def load_heatmap_accessibility_config(
    scoring_config: dict[str, Any],
) -> HeatmapAccessibilityConfig:
    section_raw = scoring_config.get("heatmap_accessibility_scoring", {})
    section = section_raw if isinstance(section_raw, dict) else {}

    weights_raw = section.get("weights")
    weights = weights_raw if isinstance(weights_raw, dict) else {}
    radii_raw = section.get("radius_m")
    radii = radii_raw if isinstance(radii_raw, dict) else {}
    train_multiline_raw = section.get("train_station_multiline")
    train_multiline = (
        train_multiline_raw
        if isinstance(train_multiline_raw, dict)
        else {}
    )

    config = HeatmapAccessibilityConfig(
        train_weight=_read_float(
            weights.get("train_proximity"),
            default=_DEFAULT_TRAIN_WEIGHT,
        ),
        bus_weight=_read_float(
            weights.get("bus_proximity"),
            default=_DEFAULT_BUS_WEIGHT,
        ),
        facilities_weight=_read_float(
            weights.get("facilities_proximity"),
            default=_DEFAULT_FACILITIES_WEIGHT,
        ),
        train_radius_m=_read_float(
            radii.get("train_proximity"),
            default=_DEFAULT_TRAIN_RADIUS_M,
            minimum=1.0,
        ),
        bus_radius_m=_read_float(
            radii.get("bus_proximity"),
            default=_DEFAULT_BUS_RADIUS_M,
            minimum=1.0,
        ),
        facilities_radius_m=_read_float(
            radii.get("facilities_proximity"),
            default=_DEFAULT_FACILITIES_RADIUS_M,
            minimum=1.0,
        ),
        train_multiline_bonus_weight=max(
            0.0,
            min(
                1.0,
                _read_float(
                    train_multiline.get("bonus_weight"),
                    default=_TRAIN_MULTILINE_BONUS_WEIGHT,
                    minimum=0.0,
                ),
            ),
        ),
        train_multiline_decay=max(
            0.0,
            min(
                1.0,
                _read_float(
                    train_multiline.get("decay"),
                    default=_TRAIN_MULTILINE_DECAY,
                    minimum=0.0,
                ),
            ),
        ),
        train_multiline_radius_m=_read_float(
            train_multiline.get("radius_m"),
            default=_TRAIN_MULTILINE_RADIUS_M,
            minimum=1.0,
        ),
    )
    if config.total_weight <= 0:
        return HeatmapAccessibilityConfig(
            train_weight=_DEFAULT_TRAIN_WEIGHT,
            bus_weight=_DEFAULT_BUS_WEIGHT,
            facilities_weight=_DEFAULT_FACILITIES_WEIGHT,
            train_radius_m=config.train_radius_m,
            bus_radius_m=config.bus_radius_m,
            facilities_radius_m=config.facilities_radius_m,
            train_multiline_bonus_weight=config.train_multiline_bonus_weight,
            train_multiline_decay=config.train_multiline_decay,
            train_multiline_radius_m=config.train_multiline_radius_m,
        )
    return config


def load_accessibility_weight_presets(
    scoring_config: dict[str, Any],
) -> list[AccessibilityWeightProfile]:
    """Load built-in accessibility weight presets from scoring.yaml.

    Returns an empty list if the section is absent or malformed.
    Presets are returned in the order they appear in the config file.
    """
    raw = scoring_config.get("accessibility_weight_presets")
    if not isinstance(raw, list):
        return []

    presets: list[AccessibilityWeightProfile] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        description = item.get("description", "")
        weights_raw = item.get("weights")
        if not isinstance(weights_raw, dict):
            continue
        # Clamp weights to [0, 100] — skip invalid entries.
        weights: dict[str, int] = {}
        for code, val in weights_raw.items():
            try:
                w = int(val)
            except (TypeError, ValueError):
                continue
            weights[code] = max(0, min(100, w))
        presets.append(
            AccessibilityWeightProfile(
                name=name.strip(),
                description=description if isinstance(description, str) else "",
                weights=weights,
                builtin=True,
            )
        )
    return presets


def apply_weights(
    signals: dict[str, float],
    weights: dict[str, int],
    *,
    default_weights: dict[str, int] | None = None,
) -> float:
    """Compute a normalized weighted accessibility score from per-family signals.

    Normalization contract (per spec):
    - Each weight is an integer in [0, 100].
    - Zero-weight dimensions are excluded from the weighted sum.
    - Remaining weights are normalized to sum-to-1.
    - If all weights are zero (or the resolved weight vector is empty after
      filtering unknown codes), the ``default_weights`` are applied instead.
    - Unknown family codes (not in ``signals``) are silently ignored.

    Args:
        signals: Mapping of family_code → proximity float in [0.0, 1.0].
        weights: Mapping of family_code → integer weight in [0, 100].
        default_weights: Fallback weights applied when all supplied weights are
            zero.  When None and all-zero is detected, returns 0.0.

    Returns:
        Weighted accessibility score in [0.0, 1.0].
    """
    # Filter to known signal codes only; drop zero-weight entries.
    active: dict[str, int] = {
        code: w
        for code, w in weights.items()
        if code in signals and w > 0
    }

    if not active:
        # All weights zero or all unknown — fall back to default.
        if default_weights is not None:
            active = {
                code: w
                for code, w in default_weights.items()
                if code in signals and w > 0
            }
        if not active:
            return 0.0

    total_weight = sum(active.values())
    if total_weight <= 0:
        return 0.0

    weighted_sum = sum(signals[code] * w for code, w in active.items())
    return weighted_sum / total_weight


def _effective_window_clause(as_of: date):
    return and_(
        Amenity.effective_from <= as_of,
        or_(Amenity.effective_to.is_(None), Amenity.effective_to > as_of),
    )


async def _load_property_anchors(session: AsyncSession) -> list[tuple[int, float, float]]:
    rows = (
        await session.execute(
            select(Property.id, Property.lat, Property.lon)
            .where(Property.lat.is_not(None), Property.lon.is_not(None))
            .order_by(Property.id.asc())
        )
    ).all()
    return [(int(row.id), float(row.lat), float(row.lon)) for row in rows]


async def _load_operational_train_points(
    session: AsyncSession,
    *,
    as_of: date,
) -> list[tuple[float, float]]:
    rows = (
        await session.execute(
            select(RailStation.lat, RailStation.lon)
            .where(
                RailStation.status == _OPERATIONAL_STATUS,
                RailStation.effective_from <= as_of,
                or_(RailStation.effective_to.is_(None), RailStation.effective_to > as_of),
            )
            .order_by(RailStation.id.asc())
        )
    ).all()
    return [(float(row.lat), float(row.lon)) for row in rows]


async def _load_operational_train_points_by_line(
    session: AsyncSession,
    *,
    as_of: date,
) -> dict[str, list[tuple[float, float]]]:
    rows = (
        await session.execute(
            select(
                RailLine.line_code,
                RailStation.lat,
                RailStation.lon,
            )
            .join(RailStationLine, RailStationLine.rail_line_id == RailLine.id)
            .join(RailStation, RailStation.id == RailStationLine.rail_station_id)
            .where(
                RailLine.status == _OPERATIONAL_STATUS,
                RailLine.effective_from <= as_of,
                or_(RailLine.effective_to.is_(None), RailLine.effective_to > as_of),
                RailStationLine.status == _OPERATIONAL_STATUS,
                RailStationLine.effective_from <= as_of,
                or_(RailStationLine.effective_to.is_(None), RailStationLine.effective_to > as_of),
                RailStation.status == _OPERATIONAL_STATUS,
                RailStation.effective_from <= as_of,
                or_(RailStation.effective_to.is_(None), RailStation.effective_to > as_of),
            )
            .order_by(RailLine.line_code.asc(), RailStation.id.asc())
        )
    ).all()
    by_line: dict[str, list[tuple[float, float]]] = {}
    for row in rows:
        by_line.setdefault(str(row.line_code), []).append(
            (float(row.lat), float(row.lon))
        )
    return by_line


async def _load_operational_bus_points(
    session: AsyncSession,
    *,
    as_of: date,
) -> list[tuple[float, float]]:
    rows = (
        await session.execute(
            select(Amenity.lat, Amenity.lon)
            .join(FacilityType, FacilityType.id == Amenity.facility_type_id)
            .where(
                FacilityType.code == _BUS_FACILITY_CODE,
                Amenity.status == _OPERATIONAL_STATUS,
                _effective_window_clause(as_of),
            )
            .order_by(Amenity.id.asc())
        )
    ).all()
    return [(float(row.lat), float(row.lon)) for row in rows]


async def _load_operational_facility_points(
    session: AsyncSession,
    *,
    as_of: date,
) -> list[tuple[float, float]]:
    rows = (
        await session.execute(
            select(Amenity.lat, Amenity.lon)
            .join(FacilityType, FacilityType.id == Amenity.facility_type_id)
            .where(
                FacilityType.code.notin_(_EXCLUDED_FACILITY_CODES_FOR_FACILITIES),
                Amenity.status == _OPERATIONAL_STATUS,
                _effective_window_clause(as_of),
            )
            .order_by(Amenity.id.asc())
        )
    ).all()
    return [(float(row.lat), float(row.lon)) for row in rows]


async def _load_active_facility_families(
    session: AsyncSession,
) -> list[tuple[str, str]]:
    """Return (code, display_name) pairs for all FacilityFamily records, sorted by code."""
    rows = (
        await session.execute(
            select(FacilityFamily.code, FacilityFamily.display_name)
            .order_by(FacilityFamily.code.asc())
        )
    ).all()
    return [(str(row.code), str(row.display_name)) for row in rows]


async def _load_family_amenity_points(
    session: AsyncSession,
    *,
    family_code: str,
    as_of: date,
) -> list[tuple[float, float]]:
    """Load operational amenity coordinates for a given facility family (excluding bus_stop)."""
    rows = (
        await session.execute(
            select(Amenity.lat, Amenity.lon)
            .join(FacilityType, FacilityType.id == Amenity.facility_type_id)
            .join(FacilityFamily, FacilityFamily.id == FacilityType.facility_family_id)
            .where(
                FacilityFamily.code == family_code,
                Amenity.status == _OPERATIONAL_STATUS,
                _effective_window_clause(as_of),
            )
            .order_by(Amenity.id.asc())
        )
    ).all()
    return [(float(row.lat), float(row.lon)) for row in rows]


async def _load_expressway_sub_segments(
    session: AsyncSession,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Load expressway segments and decompose multi-vertex polylines into sub-segments.

    Returns four flat arrays (lat1, lon1, lat2, lon2) of consecutive vertex pairs
    suitable for point-to-segment distance computation.
    """
    rows = (
        await session.execute(
            select(
                RoadLineSegment.path_json,
                RoadLineSegment.start_lat,
                RoadLineSegment.start_lon,
                RoadLineSegment.end_lat,
                RoadLineSegment.end_lon,
            )
            .join(RoadLine, RoadLine.id == RoadLineSegment.road_line_id)
            .where(
                RoadLine.road_class == "expressway",
                RoadLine.status == _OPERATIONAL_STATUS,
                RoadLineSegment.status == _OPERATIONAL_STATUS,
            )
            .order_by(RoadLineSegment.id.asc())
        )
    ).all()

    lat1_list: list[float] = []
    lon1_list: list[float] = []
    lat2_list: list[float] = []
    lon2_list: list[float] = []

    for row in rows:
        path = row.path_json
        if path and len(path) >= 2:
            # Decompose polyline into consecutive vertex pairs.
            # path_json stores coordinates in GeoJSON order: [lon, lat].
            for j in range(len(path) - 1):
                p1, p2 = path[j], path[j + 1]
                if len(p1) >= 2 and len(p2) >= 2:
                    lat1_list.append(float(p1[1]))
                    lon1_list.append(float(p1[0]))
                    lat2_list.append(float(p2[1]))
                    lon2_list.append(float(p2[0]))
        elif row.start_lat is not None and row.end_lat is not None:
            # Fallback to start/end points.
            lat1_list.append(float(row.start_lat))
            lon1_list.append(float(row.start_lon))
            lat2_list.append(float(row.end_lat))
            lon2_list.append(float(row.end_lon))

    return (
        np.array(lat1_list, dtype=np.float64),
        np.array(lon1_list, dtype=np.float64),
        np.array(lat2_list, dtype=np.float64),
        np.array(lon2_list, dtype=np.float64),
    )


_FREEHOLD_SENTINEL = 999
_FREEHOLD_EQUIVALENT_YEARS = 120
_VALUE_FOR_MONEY_WINDOW_MONTHS = 36


class _PropertyPsfSummary(NamedTuple):
    psf: float
    size_sqft: float
    lease_commence_year: int | None
    lease_total_years: int | None
    is_freehold: bool


def _is_freehold_tenure(tenure: str | None) -> bool:
    cleaned = (tenure or "").strip().lower()
    return cleaned.startswith("freehold") or cleaned.startswith("999999 yrs")


def _value_window_bounds(
    as_of: date,
    *,
    months: int = _VALUE_FOR_MONEY_WINDOW_MONTHS,
) -> tuple[datetime, datetime]:
    """Return inclusive naive datetime bounds for the recency window ending on ``as_of``."""
    total_months = as_of.year * 12 + (as_of.month - 1) - months
    start_year, start_month0 = divmod(total_months, 12)
    start_month = start_month0 + 1
    start_day = min(as_of.day, calendar.monthrange(start_year, start_month)[1])
    start_dt = datetime(start_year, start_month, start_day, 0, 0, 0)
    end_dt = datetime(as_of.year, as_of.month, as_of.day, 23, 59, 59, 999999)
    return start_dt, end_dt


def _remaining_lease_years(
    commence_year: int | None,
    total_years: int | None,
    current_year: int,
    *,
    is_freehold: bool = False,
    tenure: str | None = None,
) -> float | None:
    """Compute remaining lease years.

    Explicit freehold and >=500-year leases are treated as 120 years.
    Unknown leases (``total_years is None`` without freehold evidence) return ``None``
    rather than silently upgrading to freehold.
    """
    if is_freehold or _is_freehold_tenure(tenure):
        return float(_FREEHOLD_EQUIVALENT_YEARS)
    if total_years is None:
        return None
    if total_years >= 500:
        return float(_FREEHOLD_EQUIVALENT_YEARS)
    if commence_year is None:
        return float(max(1, total_years))
    remaining = total_years - (current_year - commence_year)
    return float(max(1, remaining))


def _sqft_bucket_index(size_sqft: float) -> int:
    """Return the bucket index for a given sqft value."""
    for i, boundary in enumerate(_SQFT_BUCKET_BOUNDARIES):
        if size_sqft < boundary:
            return i
    return len(_SQFT_BUCKET_BOUNDARIES)


# Freehold has no lease length to store, and neither does a 999,999-year lease.
_LEASE_KNOWN = or_(
    Transaction.lease_total_years.is_not(None),
    Transaction.tenure.ilike("freehold%"),
    Transaction.tenure.like("999999 yrs%"),
)


async def _load_psf_by_sqft_bucket(
    session: AsyncSession,
    *,
    as_of: date | None = None,
) -> dict[int, list[float]]:
    """Load sorted lease-normalized PSF values grouped by sqft bucket within the recency window.

    Scopes benchmark sales to the active 36-month window ending at ``as_of`` and
    normalizes remaining lease years against ``as_of.year``.
    """
    from bisect import insort

    resolved_as_of = as_of or _current_singapore_date()
    current_year = resolved_as_of.year
    window_start, window_end = _value_window_bounds(resolved_as_of)

    rows = (
        await session.execute(
            select(
                Transaction.psf,
                Transaction.size_sqft,
                Transaction.lease_commence_year,
                Transaction.lease_total_years,
                Transaction.tenure,
            ).where(
                Transaction.psf.is_not(None),
                Transaction.psf > 0,
                Transaction.size_sqft.is_not(None),
                Transaction.size_sqft > 0,
                Transaction.property_id.is_not(None),
                Transaction.price_sgd.is_not(None),
                Transaction.contract_date.is_not(None),
                Transaction.contract_date >= window_start,
                Transaction.contract_date <= window_end,
                _LEASE_KNOWN,
            )
        )
    ).all()

    buckets: dict[int, list[float]] = {}
    for row in rows:
        remaining = _remaining_lease_years(
            row.lease_commence_year,
            row.lease_total_years,
            current_year,
            tenure=row.tenure,
        )
        if remaining is None or remaining <= 0:
            continue
        normalized_psf = float(row.psf) / remaining
        bucket = _sqft_bucket_index(float(row.size_sqft))
        psf_list = buckets.setdefault(bucket, [])
        insort(psf_list, normalized_psf)

    return buckets


async def _load_property_window_psf(
    session: AsyncSession,
    *,
    as_of: date | None = None,
) -> dict[int, _PropertyPsfSummary]:
    """Load each property's deterministic window median sale PSF, size, and lease info."""
    resolved_as_of = as_of or _current_singapore_date()
    window_start, window_end = _value_window_bounds(resolved_as_of)

    rows = (
        await session.execute(
            select(
                Transaction.property_id,
                Transaction.psf,
                Transaction.size_sqft,
                Transaction.lease_commence_year,
                Transaction.lease_total_years,
                Transaction.tenure,
                Transaction.contract_date,
                Transaction.id,
            )
            .where(
                Transaction.property_id.is_not(None),
                Transaction.psf.is_not(None),
                Transaction.psf > 0,
                Transaction.size_sqft.is_not(None),
                Transaction.size_sqft > 0,
                Transaction.price_sgd.is_not(None),
                Transaction.contract_date.is_not(None),
                Transaction.contract_date >= window_start,
                Transaction.contract_date <= window_end,
                _LEASE_KNOWN,
            )
            .order_by(
                Transaction.property_id.asc(),
                Transaction.contract_date.desc(),
                Transaction.id.desc(),
            )
        )
    ).all()

    grouped: dict[int, list[Any]] = {}
    for row in rows:
        grouped.setdefault(int(row.property_id), []).append(row)

    summaries: dict[int, _PropertyPsfSummary] = {}
    for property_id, prop_rows in grouped.items():
        latest = prop_rows[0]
        commence = (
            int(latest.lease_commence_year)
            if latest.lease_commence_year is not None
            else None
        )
        total = (
            int(latest.lease_total_years)
            if latest.lease_total_years is not None
            else None
        )
        is_freehold = _is_freehold_tenure(latest.tenure) or (
            total is not None and total >= 500
        )
        if total is None and not is_freehold:
            continue
        summaries[property_id] = _PropertyPsfSummary(
            psf=float(median(float(r.psf) for r in prop_rows)),
            size_sqft=float(median(float(r.size_sqft) for r in prop_rows)),
            lease_commence_year=commence,
            lease_total_years=total,
            is_freehold=is_freehold,
        )
    return summaries


async def _load_property_latest_psf(
    session: AsyncSession,
    *,
    as_of: date | None = None,
) -> dict[int, tuple[float, float, int | None, int | None]]:
    """Load each property's deterministic window median sale PSF, size, and lease info."""
    summaries = await _load_property_window_psf(session, as_of=as_of)
    return {
        property_id: (
            summary.psf,
            summary.size_sqft,
            summary.lease_commence_year,
            summary.lease_total_years,
        )
        for property_id, summary in summaries.items()
    }


def _compute_value_for_money_signal(
    psf: float,
    size_sqft: float,
    psf_by_bucket: dict[int, list[float]],
    lease_commence_year: int | None = None,
    lease_total_years: int | None = None,
    current_year: int | None = None,
    *,
    is_freehold: bool = False,
    tenure: str | None = None,
) -> float | None:
    """Compute value-for-money signal as inverse lease-normalized PSF percentile.

    PSF is divided by remaining lease years so that a 99-year lease property
    is comparable to a freehold one. The normalized PSF is then ranked within
    its sqft bucket. Lower normalized PSF = better value = higher score.

    Returns ``None`` when remaining lease years cannot be determined (unknown lease),
    and returns ``0.5`` (neutral) if the bucket has fewer than 5 transactions.
    """
    from bisect import bisect_left

    resolved_year = current_year if current_year is not None else _current_singapore_date().year
    remaining = _remaining_lease_years(
        lease_commence_year,
        lease_total_years,
        resolved_year,
        is_freehold=is_freehold,
        tenure=tenure,
    )
    if remaining is None or remaining <= 0:
        return None
    normalized_psf = psf / remaining

    bucket = _sqft_bucket_index(size_sqft)
    bucket_psfs = psf_by_bucket.get(bucket)
    if bucket_psfs is None or len(bucket_psfs) < 5:
        return 0.5

    rank = bisect_left(bucket_psfs, normalized_psf)
    percentile = rank / (len(bucket_psfs) - 1) if len(bucket_psfs) > 1 else 0.5
    # Invert: low normalized PSF = high value
    return round(max(0.0, min(1.0, 1.0 - percentile)), 6)


def _closest_distance_m(
    origin_lat: float,
    origin_lon: float,
    points: list[tuple[float, float]],
) -> float | None:
    if not points:
        return None
    return min(
        haversine_distance_m(origin_lat, origin_lon, lat, lon)
        for lat, lon in points
    )


def _proximity_signal(distance_m: float | None, radius_m: float) -> float:
    if distance_m is None or distance_m >= radius_m:
        return 0.0
    return max(0.0, 1.0 - (distance_m / radius_m))


# ---------------------------------------------------------------------------
# NumPy-vectorized haversine helpers
# ---------------------------------------------------------------------------

_EARTH_RADIUS_M = 6_371_000.0


def _vec_haversine_distances_m(
    prop_lats: np.ndarray,
    prop_lons: np.ndarray,
    point_lats: np.ndarray,
    point_lons: np.ndarray,
) -> np.ndarray:
    """Compute pairwise haversine distances between N properties and M points.

    Args:
        prop_lats:  shape [N] — property latitudes in degrees.
        prop_lons:  shape [N] — property longitudes in degrees.
        point_lats: shape [M] — point latitudes in degrees.
        point_lons: shape [M] — point longitudes in degrees.

    Returns:
        Distance matrix of shape [N, M] in metres.
    """
    # Convert to radians and broadcast to [N, M].
    lat1 = np.radians(prop_lats[:, np.newaxis])   # [N, 1]
    lon1 = np.radians(prop_lons[:, np.newaxis])   # [N, 1]
    lat2 = np.radians(point_lats[np.newaxis, :])  # [1, M]
    lon2 = np.radians(point_lons[np.newaxis, :])  # [1, M]

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = np.sin(dlat / 2.0) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2.0) ** 2
    c = 2.0 * np.arcsin(np.minimum(1.0, np.sqrt(a)))
    return _EARTH_RADIUS_M * c  # [N, M]


def _vec_min_distances_m(dist_matrix: np.ndarray) -> np.ndarray:
    """Return the closest-point distance for each property.

    Args:
        dist_matrix: shape [N, M] — pairwise distances in metres.

    Returns:
        Array of shape [N] with the minimum distance to any point.
        Returns an array filled with inf if M == 0.
    """
    if dist_matrix.shape[1] == 0:
        return np.full(dist_matrix.shape[0], np.inf)
    return dist_matrix.min(axis=1)  # [N]


def _vec_point_to_segment_distances_m(
    prop_lats: np.ndarray,
    prop_lons: np.ndarray,
    seg_lat1: np.ndarray,
    seg_lon1: np.ndarray,
    seg_lat2: np.ndarray,
    seg_lon2: np.ndarray,
) -> np.ndarray:
    """Compute minimum perpendicular distance from N properties to M segments.

    For each property point P and line segment A→B, projects P onto AB,
    clamps to segment bounds, then computes haversine distance. Uses a
    local-planar approximation for the projection step (valid for short
    segments at Singapore latitudes) and haversine for the final distance.

    Args:
        prop_lats:  shape [N] — property latitudes in degrees.
        prop_lons:  shape [N] — property longitudes in degrees.
        seg_lat1:   shape [M] — segment start latitudes in degrees.
        seg_lon1:   shape [M] — segment start longitudes in degrees.
        seg_lat2:   shape [M] — segment end latitudes in degrees.
        seg_lon2:   shape [M] — segment end longitudes in degrees.

    Returns:
        Array of shape [N] — minimum distance in metres to any segment.
    """
    n = len(prop_lats)
    m = len(seg_lat1)
    if n == 0:
        return np.empty(0, dtype=np.float64)
    if m == 0:
        return np.full(n, np.inf, dtype=np.float64)

    # Convert to radians for projection.
    p_lat = np.radians(prop_lats)[:, np.newaxis]   # [N, 1]
    p_lon = np.radians(prop_lons)[:, np.newaxis]
    a_lat = np.radians(seg_lat1)[np.newaxis, :]    # [1, M]
    a_lon = np.radians(seg_lon1)[np.newaxis, :]
    b_lat = np.radians(seg_lat2)[np.newaxis, :]
    b_lon = np.radians(seg_lon2)[np.newaxis, :]

    # Local planar offsets from A (scaled by cos(lat) for longitude).
    cos_lat = np.cos(a_lat)
    dx_ab = (b_lon - a_lon) * cos_lat
    dy_ab = b_lat - a_lat
    dx_ap = (p_lon - a_lon) * cos_lat
    dy_ap = p_lat - a_lat

    # Dot products for projection: t = dot(AP, AB) / dot(AB, AB), clamped [0, 1].
    ab_sq = dx_ab * dx_ab + dy_ab * dy_ab
    # Avoid division by zero for degenerate (zero-length) segments.
    safe_ab_sq = np.where(ab_sq > 0, ab_sq, 1.0)
    t = np.clip((dx_ap * dx_ab + dy_ap * dy_ab) / safe_ab_sq, 0.0, 1.0)
    # For degenerate segments, project to A (t=0).
    t = np.where(ab_sq > 0, t, 0.0)

    # Projected point in radians.
    proj_lat = a_lat + t * (b_lat - a_lat)  # [N, M]
    proj_lon = a_lon + t * (b_lon - a_lon)

    # Haversine distance P → projected point.
    dlat = proj_lat - p_lat
    dlon = proj_lon - p_lon
    a_hav = np.sin(dlat / 2.0) ** 2 + np.cos(p_lat) * np.cos(proj_lat) * np.sin(dlon / 2.0) ** 2
    c = 2.0 * np.arcsin(np.minimum(1.0, np.sqrt(a_hav)))
    dists = _EARTH_RADIUS_M * c  # [N, M]

    return dists.min(axis=1)  # [N]


def _vec_proximity_signals(min_dists: np.ndarray, radius_m: float) -> np.ndarray:
    """Vectorized proximity signal: max(0, 1 - distance / radius).

    Args:
        min_dists: shape [N] — minimum distances in metres.
        radius_m:  Search radius in metres.

    Returns:
        Array of shape [N] with proximity signals in [0.0, 1.0].
    """
    return np.maximum(0.0, 1.0 - min_dists / radius_m)  # [N]


def _vec_compose_train_line_proximity(
    line_signal_arrays: list[np.ndarray],
    *,
    n_props: int,
    bonus_weight: float = _TRAIN_MULTILINE_BONUS_WEIGHT,
    decay: float = _TRAIN_MULTILINE_DECAY,
) -> np.ndarray:
    """Compose per-line train proximity signals with diminishing-return bonus.

    Each line contributes its nearest-station proximity signal in [0, 1]. Signals
    are sorted descending per property so the best-connected line anchors the base
    score and additional lines add decayed bonus.
    """
    if n_props <= 0:
        return np.empty(0, dtype=np.float64)
    if len(line_signal_arrays) == 0:
        return np.zeros(n_props, dtype=np.float64)

    signal_matrix = np.column_stack(line_signal_arrays)  # [N, L]
    sorted_desc = np.sort(signal_matrix, axis=1)[:, ::-1]
    base = sorted_desc[:, 0]

    if sorted_desc.shape[1] == 1:
        return base

    extras = sorted_desc[:, 1:]
    decay_weights = np.power(decay, np.arange(extras.shape[1], dtype=np.float64))
    bonus = (extras * decay_weights[np.newaxis, :]).sum(axis=1)
    return np.minimum(1.0, base + bonus_weight * bonus)


def _normalized_score(
    config: HeatmapAccessibilityConfig,
    *,
    train: float,
    bus: float,
    facilities: float,
) -> float:
    weighted = (
        (train * config.train_weight)
        + (bus * config.bus_weight)
        + (facilities * config.facilities_weight)
    )
    if config.total_weight <= 0:
        return 0.0
    return weighted / config.total_weight


async def _geodata_input_snapshot(
    session: AsyncSession,
    *,
    as_of: date,
) -> dict[str, Any]:
    property_count, property_updated_at = (
        await session.execute(
            select(func.count(Property.id), func.max(Property.updated_at)).where(
                Property.lat.is_not(None),
                Property.lon.is_not(None),
            )
        )
    ).one()
    train_count, train_updated_at = (
        await session.execute(
            select(func.count(RailStation.id), func.max(RailStation.updated_at)).where(
                RailStation.status == _OPERATIONAL_STATUS,
                RailStation.effective_from <= as_of,
                or_(RailStation.effective_to.is_(None), RailStation.effective_to > as_of),
            )
        )
    ).one()
    bus_count, bus_updated_at = (
        await session.execute(
            select(func.count(Amenity.id), func.max(Amenity.updated_at))
            .join(FacilityType, FacilityType.id == Amenity.facility_type_id)
            .where(
                FacilityType.code == _BUS_FACILITY_CODE,
                Amenity.status == _OPERATIONAL_STATUS,
                _effective_window_clause(as_of),
            )
        )
    ).one()
    facilities_count, facilities_updated_at = (
        await session.execute(
            select(func.count(Amenity.id), func.max(Amenity.updated_at))
            .join(FacilityType, FacilityType.id == Amenity.facility_type_id)
            .where(
                FacilityType.code.notin_(_EXCLUDED_FACILITY_CODES_FOR_FACILITIES),
                Amenity.status == _OPERATIONAL_STATUS,
                _effective_window_clause(as_of),
            )
        )
    ).one()

    # Include the set of active FacilityFamily codes in the snapshot so that
    # adding a new family triggers a full recompute.
    family_codes_rows = (
        await session.execute(
            select(FacilityFamily.code).order_by(FacilityFamily.code.asc())
        )
    ).scalars().all()
    family_codes = sorted(str(c) for c in family_codes_rows)

    tx_count, tx_max_contract_date = (
        await session.execute(
            select(func.count(Transaction.id), func.max(Transaction.contract_date)).where(
                Transaction.psf.is_not(None),
                Transaction.size_sqft.is_not(None),
                Transaction.size_sqft > 0,
                Transaction.property_id.is_not(None),
            )
        )
    ).one()
    expressway_line_count, expressway_line_updated_at = (
        await session.execute(
            select(func.count(RoadLine.id), func.max(RoadLine.updated_at)).where(
                RoadLine.road_class == "expressway",
                RoadLine.status == _OPERATIONAL_STATUS,
            )
        )
    ).one()
    expressway_segment_count, expressway_segment_updated_at = (
        await session.execute(
            select(func.count(RoadLineSegment.id), func.max(RoadLineSegment.updated_at))
            .join(RoadLine, RoadLine.id == RoadLineSegment.road_line_id)
            .where(
                RoadLine.road_class == "expressway",
                RoadLine.status == _OPERATIONAL_STATUS,
                RoadLineSegment.status == _OPERATIONAL_STATUS,
            )
        )
    ).one()

    return {
        "property_anchor_count": int(property_count),
        "property_anchor_updated_at": property_updated_at.isoformat()
        if property_updated_at is not None
        else None,
        "train_point_count": int(train_count),
        "train_points_updated_at": train_updated_at.isoformat()
        if train_updated_at is not None
        else None,
        "bus_point_count": int(bus_count),
        "bus_points_updated_at": bus_updated_at.isoformat()
        if bus_updated_at is not None
        else None,
        "facilities_point_count": int(facilities_count),
        "facilities_points_updated_at": facilities_updated_at.isoformat()
        if facilities_updated_at is not None
        else None,
        "facility_family_codes": family_codes,
        "transaction_count_with_psf": int(tx_count or 0),
        "transaction_max_contract_date": tx_max_contract_date.isoformat()
        if tx_max_contract_date is not None
        else None,
        "expressway_line_count": int(expressway_line_count or 0),
        "expressway_line_updated_at": expressway_line_updated_at.isoformat()
        if expressway_line_updated_at is not None
        else None,
        "expressway_segment_count": int(expressway_segment_count or 0),
        "expressway_segment_updated_at": expressway_segment_updated_at.isoformat()
        if expressway_segment_updated_at is not None
        else None,
    }


def _inputs_fingerprint(
    *,
    as_of: date,
    config: HeatmapAccessibilityConfig,
    snapshot: dict[str, Any],
) -> str:
    payload: dict[str, Any] = {
        "as_of": as_of.isoformat(),
        "weights": {
            "train_proximity": config.train_weight,
            "bus_proximity": config.bus_weight,
            "facilities_proximity": config.facilities_weight,
        },
        "radius_m": {
            "train_proximity": config.train_radius_m,
            "bus_proximity": config.bus_radius_m,
            "facilities_proximity": config.facilities_radius_m,
        },
        "train_station_multiline": {
            "bonus_weight": config.train_multiline_bonus_weight,
            "decay": config.train_multiline_decay,
            "radius_m": config.train_multiline_radius_m,
        },
        "inputs": snapshot,
    }
    # Include virtual signal parameters so adding/changing signals forces recompute.
    payload["virtual_signals"] = {
        "centrality": {"lat": _CBD_LAT, "lon": _CBD_LON, "radius_m": _CENTRALITY_RADIUS_M},
        "expressway": {"radius_m": _EXPRESSWAY_RADIUS_M},
        "value_for_money": {
            "buckets": _SQFT_BUCKET_BOUNDARIES,
            "window_months": _VALUE_FOR_MONEY_WINDOW_MONTHS,
        },
        "regional": {
            key: {"points": pts, "radius_m": _REGIONAL_RADIUS_M}
            for key, pts in _REGIONAL_SIGNALS
        },
    }
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _compute_family_signal_for_transport(
    lat: float,
    lon: float,
    *,
    train_points: list[tuple[float, float]],
    bus_points: list[tuple[float, float]],
    train_radius_m: float,
    bus_radius_m: float,
) -> float:
    """Compute a blended transport proximity signal for the 'transport' family.

    Averages the train and bus proximity signals with equal weight (0.5/0.5)
    to produce a single composite transport-family signal in [0.0, 1.0].
    """
    train_sig = _proximity_signal(_closest_distance_m(lat, lon, train_points), train_radius_m)
    bus_sig = _proximity_signal(_closest_distance_m(lat, lon, bus_points), bus_radius_m)
    return (train_sig + bus_sig) / 2.0


async def precompute_heatmap_accessibility_scores(
    session: AsyncSession,
    *,
    scoring_config: dict[str, Any],
    as_of: date | None = None,
) -> HeatmapAccessibilityPrecomputeResult:
    """Compute and persist deterministic accessibility scores for heatmap usage.

    Stores per-family proximity signals in the ``family_signals`` JSON column,
    which is the canonical runtime signal surface for heatmap weighting.
    Legacy scalar columns are still populated to satisfy the current DB schema.
    """
    resolved_as_of = as_of or _current_singapore_date()
    config = load_heatmap_accessibility_config(scoring_config)
    snapshot = await _geodata_input_snapshot(session, as_of=resolved_as_of)
    fingerprint = _inputs_fingerprint(
        as_of=resolved_as_of,
        config=config,
        snapshot=snapshot,
    )

    existing_run = (
        await session.execute(
            select(HeatmapAccessibilityRun).where(
                HeatmapAccessibilityRun.inputs_fingerprint == fingerprint
            )
        )
    ).scalar_one_or_none()
    if existing_run is not None:
        return HeatmapAccessibilityPrecomputeResult(
            run_id=existing_run.id,
            inputs_fingerprint=fingerprint,
            score_count=existing_run.score_count,
            reused_existing_run=True,
        )

    property_anchors = await _load_property_anchors(session)
    train_points = await _load_operational_train_points(session, as_of=resolved_as_of)
    train_points_by_line = await _load_operational_train_points_by_line(
        session,
        as_of=resolved_as_of,
    )
    bus_points = await _load_operational_bus_points(session, as_of=resolved_as_of)
    facility_points = await _load_operational_facility_points(session, as_of=resolved_as_of)

    # Load all active FacilityFamily codes (sorted for determinism).
    family_tuples = await _load_active_facility_families(session)
    family_codes = [code for code, _ in family_tuples]

    # Pre-load amenity points for each non-transport family to avoid N*M queries.
    family_points_cache: dict[str, list[tuple[float, float]]] = {}
    for code in family_codes:
        if code != "transport":
            family_points_cache[code] = await _load_family_amenity_points(
                session, family_code=code, as_of=resolved_as_of
            )

    # Pre-load transaction PSF data for value-for-money signal.
    psf_by_sqft_bucket = await _load_psf_by_sqft_bucket(session, as_of=resolved_as_of)
    property_window_psf = await _load_property_window_psf(session, as_of=resolved_as_of)

    # Pre-load expressway sub-segments for proximity signal.
    exp_lat1, exp_lon1, exp_lat2, exp_lon2 = await _load_expressway_sub_segments(session)

    run = HeatmapAccessibilityRun(
        as_of=resolved_as_of,
        inputs_fingerprint=fingerprint,
        train_weight=config.train_weight,
        bus_weight=config.bus_weight,
        facilities_weight=config.facilities_weight,
        train_radius_m=config.train_radius_m,
        bus_radius_m=config.bus_radius_m,
        facilities_radius_m=config.facilities_radius_m,
    )
    session.add(run)
    await session.flush()

    # -----------------------------------------------------------------------
    # Vectorized precomputation — build all signal arrays in one pass per
    # point-set rather than inside the per-property loop.
    # -----------------------------------------------------------------------

    prop_ids = [pid for pid, _, _ in property_anchors]
    prop_lats = np.array([lat for _, lat, _ in property_anchors], dtype=np.float64)
    prop_lons = np.array([lon for _, _, lon in property_anchors], dtype=np.float64)

    def _to_arrays(
        points: list[tuple[float, float]],
    ) -> tuple[np.ndarray, np.ndarray]:
        if points:
            lats = np.array([p[0] for p in points], dtype=np.float64)
            lons = np.array([p[1] for p in points], dtype=np.float64)
        else:
            lats = np.empty(0, dtype=np.float64)
            lons = np.empty(0, dtype=np.float64)
        return lats, lons

    # Legacy three-signal vectors (used for accessibility_score column).
    train_lats, train_lons = _to_arrays(train_points)
    bus_lats, bus_lons = _to_arrays(bus_points)
    facility_lats, facility_lons = _to_arrays(facility_points)

    n = len(prop_ids)

    if n > 0:
        train_min_dists = _vec_min_distances_m(
            _vec_haversine_distances_m(prop_lats, prop_lons, train_lats, train_lons)
        )
        bus_min_dists = _vec_min_distances_m(
            _vec_haversine_distances_m(prop_lats, prop_lons, bus_lats, bus_lons)
        )
        facility_min_dists = _vec_min_distances_m(
            _vec_haversine_distances_m(prop_lats, prop_lons, facility_lats, facility_lons)
        )
    else:
        train_min_dists = np.empty(0)
        bus_min_dists = np.empty(0)
        facility_min_dists = np.empty(0)

    vec_train_prox = _vec_proximity_signals(train_min_dists, config.train_radius_m)
    vec_bus_prox = _vec_proximity_signals(bus_min_dists, config.bus_radius_m)
    vec_facility_prox = _vec_proximity_signals(facility_min_dists, config.facilities_radius_m)

    # Vectorized legacy accessibility scores.
    if config.total_weight > 0:
        vec_score = (
            vec_train_prox * config.train_weight
            + vec_bus_prox * config.bus_weight
            + vec_facility_prox * config.facilities_weight
        ) / config.total_weight
    else:
        vec_score = np.zeros(n)

    # Per-family signal arrays — one [N] vector per family code.
    family_signal_arrays: dict[str, np.ndarray] = {}
    for code in family_codes:
        if code == "transport":
            # Transport = average of train and bus proximity signals.
            train_arr = _vec_proximity_signals(train_min_dists, config.train_radius_m)
            bus_arr = _vec_proximity_signals(bus_min_dists, config.bus_radius_m)
            family_signal_arrays[code] = (train_arr + bus_arr) / 2.0
        elif code == "train_station" and train_points_by_line:
            per_line_signals: list[np.ndarray] = []
            for line_points in train_points_by_line.values():
                line_lats, line_lons = _to_arrays(line_points)
                if n > 0:
                    min_dists = _vec_min_distances_m(
                        _vec_haversine_distances_m(
                            prop_lats,
                            prop_lons,
                            line_lats,
                            line_lons,
                        )
                    )
                else:
                    min_dists = np.empty(0)
                per_line_signals.append(
                    _vec_proximity_signals(min_dists, config.train_multiline_radius_m)
                )
            family_signal_arrays[code] = _vec_compose_train_line_proximity(
                per_line_signals,
                n_props=n,
                bonus_weight=config.train_multiline_bonus_weight,
                decay=config.train_multiline_decay,
            )
        else:
            pts = family_points_cache.get(code, [])
            pt_lats, pt_lons = _to_arrays(pts)
            if n > 0:
                min_dists = _vec_min_distances_m(
                    _vec_haversine_distances_m(prop_lats, prop_lons, pt_lats, pt_lons)
                )
            else:
                min_dists = np.empty(0)
            family_signal_arrays[code] = _vec_proximity_signals(min_dists, _DEFAULT_FAMILY_RADIUS_M)

    # Centrality: vectorized proximity to CBD for all properties.
    cbd_lats = np.array([_CBD_LAT], dtype=np.float64)
    cbd_lons = np.array([_CBD_LON], dtype=np.float64)
    if n > 0:
        cbd_dists = _vec_haversine_distances_m(prop_lats, prop_lons, cbd_lats, cbd_lons)
        vec_centrality = _vec_proximity_signals(cbd_dists[:, 0], _CENTRALITY_RADIUS_M)
    else:
        vec_centrality = np.empty(0)

    # Regional affinity signals — one [N] array per regional signal.
    regional_signal_arrays: dict[str, np.ndarray] = {}
    for signal_key, anchor_points in _REGIONAL_SIGNALS:
        anc_lats = np.array([p[0] for p in anchor_points], dtype=np.float64)
        anc_lons = np.array([p[1] for p in anchor_points], dtype=np.float64)
        if n > 0:
            dist_matrix = _vec_haversine_distances_m(prop_lats, prop_lons, anc_lats, anc_lons)
            # Proximity for each anchor, then take the best (max) across anchors.
            prox_matrix = np.maximum(0.0, 1.0 - dist_matrix / _REGIONAL_RADIUS_M)
            regional_signal_arrays[signal_key] = prox_matrix.max(axis=1)
        else:
            regional_signal_arrays[signal_key] = np.empty(0)

    # Expressway proximity — point-to-segment distance to nearest expressway.
    if n > 0 and len(exp_lat1) > 0:
        vec_expressway_dists = _vec_point_to_segment_distances_m(
            prop_lats, prop_lons, exp_lat1, exp_lon1, exp_lat2, exp_lon2,
        )
        vec_expressway = _vec_proximity_signals(vec_expressway_dists, _EXPRESSWAY_RADIUS_M)
    else:
        vec_expressway = np.zeros(n, dtype=np.float64)

    # -----------------------------------------------------------------------
    # Assemble HeatmapAccessibilityScore rows using pre-computed arrays.
    # -----------------------------------------------------------------------

    scores: list[HeatmapAccessibilityScore] = []
    for i, (property_id, lat, lon) in enumerate(property_anchors):
        train_proximity = float(vec_train_prox[i])
        bus_proximity = float(vec_bus_prox[i])
        facilities_proximity = float(vec_facility_prox[i])
        score = float(vec_score[i])

        # Assemble family_signals from pre-computed arrays.
        family_signals: dict[str, float] = {}
        for code in family_codes:
            family_signals[code] = round(float(family_signal_arrays[code][i]), 6)

        # Value-for-money: lease-normalized sale PSF percentile within sqft bucket.
        psf_data = property_window_psf.get(property_id)
        if psf_data is not None:
            vfm = _compute_value_for_money_signal(
                psf_data.psf,
                psf_data.size_sqft,
                psf_by_sqft_bucket,
                lease_commence_year=psf_data.lease_commence_year,
                lease_total_years=psf_data.lease_total_years,
                current_year=resolved_as_of.year,
                is_freehold=psf_data.is_freehold,
            )
            if vfm is not None:
                family_signals[_VALUE_FOR_MONEY_SIGNAL_KEY] = vfm

        # Centrality.
        family_signals[_CENTRALITY_SIGNAL_KEY] = round(float(vec_centrality[i]), 6)

        # Expressway proximity.
        family_signals[_EXPRESSWAY_SIGNAL_KEY] = round(float(vec_expressway[i]), 6)

        # Regional affinity signals.
        for signal_key in regional_signal_arrays:
            family_signals[signal_key] = round(float(regional_signal_arrays[signal_key][i]), 6)

        scores.append(
            HeatmapAccessibilityScore(
                run_id=run.id,
                property_id=property_id,
                lat=lat,
                lon=lon,
                train_proximity=round(train_proximity, 6),
                bus_proximity=round(bus_proximity, 6),
                facilities_proximity=round(facilities_proximity, 6),
                accessibility_score=round(score, 6),
                family_signals=family_signals,
            )
        )

    session.add_all(scores)
    run.score_count = len(scores)
    await session.flush()

    logger.info(
        "heatmap_accessibility_precompute_completed",
        run_id=run.id,
        as_of=resolved_as_of.isoformat(),
        score_count=run.score_count,
        train_points=len(train_points),
        bus_points=len(bus_points),
        facilities_points=len(facility_points),
        family_count=len(family_codes),
        family_codes=family_codes,
        properties_with_psf=len(property_window_psf),
        sqft_buckets=len(psf_by_sqft_bucket),
    )

    return HeatmapAccessibilityPrecomputeResult(
        run_id=run.id,
        inputs_fingerprint=fingerprint,
        score_count=run.score_count,
        reused_existing_run=False,
    )


async def load_latest_accessibility_scores(
    session: AsyncSession,
) -> tuple[HeatmapAccessibilityRun | None, list[HeatmapAccessibilityScore]]:
    """Return latest persisted accessibility run and scores for API/export use."""
    latest_run = (
        await session.execute(
            select(HeatmapAccessibilityRun).order_by(HeatmapAccessibilityRun.id.desc()).limit(1)
        )
    ).scalar_one_or_none()
    if latest_run is None:
        return (None, [])
    scores = (
        await session.execute(
            select(HeatmapAccessibilityScore)
            .where(HeatmapAccessibilityScore.run_id == latest_run.id)
            .order_by(HeatmapAccessibilityScore.property_id.asc())
        )
    ).scalars().all()
    return (latest_run, list(scores))
