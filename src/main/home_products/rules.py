"""Evidence rules: how a home's figures, class, lease and location status are decided."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from statistics import median
from typing import Any

import numpy as np
from numpy.typing import NDArray

SQFT_PER_SQM = 10.7639
MIN_SAMPLE = 3
SHORT_WINDOW, LONG_WINDOW = 12, 36
CLASS_HDB, CLASS_CONDO, CLASS_LANDED, CLASS_MIXED = 0, 1, 2, 3
LOCATION_OK, LOCATION_APPROX, LOCATION_FAILED = 0, 1, 2
# Wire contract for transaction area-kind code ``b``:
#   0 = exact, 1 = band ("about"), 2 = open-upper ("over"), 3 = open-lower ("up to")
AREA_EXACT, AREA_BAND, AREA_OPEN_BAND, AREA_OPEN_LOW = 0, 1, 2, 3
_OPEN_AREA_KINDS = frozenset({AREA_OPEN_BAND, AREA_OPEN_LOW})
# URA publishes open lower rental bands as <=30, <=50/<50, and <=100 sqm.
_OPEN_LOW_SQM = frozenset({30.0, 50.0, 100.0})
FREEHOLD, LONG_LEASE = 0, 9999
NEIGHBOUR_RANK, NEIGHBOUR_LIMIT_M = 5, 3000.0
# Singapore geographic bounds matching assets.BBOX (west, south, east, north).
SG_LAT_RANGE = (1.13, 1.50)
SG_LON_RANGE = (103.55, 104.15)
BEDROOM_BUCKETS = ("1", "2", "3", "4+")

_LANDED = re.compile(r"^(strata )?(terrace|semi-detached|detached)( house)?\b")
_LEASE_LEFT = re.compile(r"^(\d+) years?(?: (\d+) months?)?$")
_LEASE = re.compile(r"^(\d+) yrs lease commencing from (\d{4})$")
_UNIT_BEDROOM = re.compile(r"^([1-9][0-9]*)(\+)?-bedroom$", re.ASCII)


@dataclass(frozen=True, slots=True)
class Tx:
    """One transaction, already rounded to the precision that is published."""

    month: int
    is_rent: bool
    amount: int
    area: int | None
    area_kind: int
    floor: str
    unit_type: str

    @property
    def psf(self) -> float | None:
        if not self.area or self.area_kind in _OPEN_AREA_KINDS:
            return None
        return self.amount / self.area


@dataclass(frozen=True, slots=True)
class Figure:
    amount: float | None = None
    psf: float | None = None
    area: float | None = None
    count: int = 0
    window: int = 0


@dataclass(frozen=True, slots=True)
class Change:
    value: float | None
    before: int
    after: int
    mix_changed: bool


def month_index(iso_date: str) -> int:
    return int(iso_date[:4]) * 12 + int(iso_date[5:7]) - 1


def half_up(value: float | None, digits: int = 0) -> float | int | None:
    """Round halves away from zero for positives, the same way the browser does."""
    if value is None:
        return None
    scale = 10**digits
    rounded = math.floor(value * scale + 0.5)
    return rounded / scale if digits else rounded


def nearest_ten(metres: float) -> int:
    """Straight-line distances from a block's centre mean nothing to the metre."""
    return math.floor(metres / 10 + 0.5) * 10


def median_of(values: Iterable[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return float(median(present)) if present else None


def in_window(txs: Sequence[Tx], end: int, months: int, offset: int = 0) -> list[Tx]:
    return [t for t in txs if offset <= end - t.month < offset + months]


def current_window(txs: Sequence[Tx], end: int | None) -> tuple[list[Tx], int]:
    """Latest 12 months, or 36 when 12 months hold fewer than three transactions."""
    if end is None:
        return [], 0
    recent = in_window(txs, end, SHORT_WINDOW)
    if len(recent) >= MIN_SAMPLE:
        return recent, SHORT_WINDOW
    wider = in_window(txs, end, LONG_WINDOW)
    return (wider, LONG_WINDOW) if wider else ([], 0)


def figure(txs: Sequence[Tx], end: int | None) -> Figure:
    chosen, window = current_window(txs, end)
    rated = [t.psf for t in chosen if t.psf is not None]
    sized = [t.area for t in chosen if t.area and t.area_kind not in _OPEN_AREA_KINDS]
    # Published beside ``count``, so it may not rest on fewer transactions than a reader is told.
    enough = len(rated) >= MIN_SAMPLE or len(rated) == len(chosen)
    enough_area = len(sized) >= MIN_SAMPLE or len(sized) == len(chosen)
    return Figure(
        amount=median_of(t.amount for t in chosen),
        psf=median_of(rated) if enough else None,
        area=median_of(sized) if enough_area else None,
        count=len(chosen),
        window=window,
    )


def change(sales: Sequence[Tx], end: int | None) -> Change:
    if end is None:
        return Change(None, 0, 0, False)
    after = [t for t in in_window(sales, end, 12) if t.psf is not None]
    before = [t for t in in_window(sales, end, 12, 12) if t.psf is not None]
    if min(len(after), len(before)) < MIN_SAMPLE:
        return Change(None, len(before), len(after), False)
    new, old = median_of(t.psf for t in after), median_of(t.psf for t in before)
    new_area, old_area = median_of(t.area for t in after), median_of(t.area for t in before)
    if (
        not (new and old and new_area and old_area)
        or new <= 0
        or old <= 0
        or new_area <= 0
        or old_area <= 0
    ):
        return Change(None, len(before), len(after), False)
    return Change(new / old - 1, len(before), len(after), abs(new_area / old_area - 1) > 0.15)


def rent_change(rents: Sequence[Tx], end: int | None) -> Change:
    """12-month rent change on PSF when bounded areas exist, else monthly rent.

    Open-ended rental bounds carry ``psf is None`` and are never used for PSF. Only rentals with
    positive amounts are counted. When any positive PSF-eligible rental appears in either 12-month
    window, PSF is used exclusively so open-ended bounds cannot distort a rent swing; monthly rent
    is used only when neither window has positive PSF-eligible rentals (HDB rentals, or private
    homes whose rentals all have open/missing area), flagging composition changes via
    ``(unit_type, area_kind)``.
    """
    if end is None:
        return Change(None, 0, 0, False)
    positive = [t for t in rents if t.amount > 0]
    after_all = in_window(positive, end, 12)
    before_all = in_window(positive, end, 12, 12)
    if any(t.psf is not None for t in after_all) or any(t.psf is not None for t in before_all):
        return change(positive, end)
    if min(len(after_all), len(before_all)) < MIN_SAMPLE:
        return Change(None, len(before_all), len(after_all), False)
    new = median_of(float(t.amount) for t in after_all)
    old = median_of(float(t.amount) for t in before_all)
    if not (new and old) or new <= 0 or old <= 0:
        return Change(None, len(before_all), len(after_all), False)
    before_kinds = {(t.unit_type, t.area_kind) for t in before_all}
    after_kinds = {(t.unit_type, t.area_kind) for t in after_all}
    unknown_hdb = any(t.area is None and not t.unit_type for t in (*before_all, *after_all))
    mix_changed = before_kinds != after_kinds or len(before_kinds) > 1 or unknown_hdb
    return Change(new / old - 1, len(before_all), len(after_all), mix_changed)


def bedroom_bucket(unit_type: str) -> str | None:
    """Normalizes a private rental's bedroom unit_type to '1'|'2'|'3'|'4+'.

    Accepts canonical forms such as ``'2-bedroom'``, ``'5-bedroom'``, and ``'4+-bedroom'``.
    Open-ended counts below 4 (e.g. ``'3+-bedroom'``) are ambiguous across buckets and return
    ``None``.
    """
    m = _UNIT_BEDROOM.match(unit_type.strip().lower())
    if not m:
        return None
    count = int(m[1])
    if m[2] is not None and count < 4:
        return None
    return "4+" if count >= 4 else str(count)


def is_sg_coord(lat: Any, lon: Any) -> bool:
    """True when (lat, lon) are finite non-boolean numbers within Singapore bounds."""
    if (
        isinstance(lat, bool)
        or isinstance(lon, bool)
        or not isinstance(lat, (int, float))
        or not isinstance(lon, (int, float))
    ):
        return False
    return (
        math.isfinite(lat)
        and math.isfinite(lon)
        and SG_LAT_RANGE[0] <= lat <= SG_LAT_RANGE[1]
        and SG_LON_RANGE[0] <= lon <= SG_LON_RANGE[1]
    )


def private_yield(sale: Figure, rent: Figure) -> float | None:
    if sale.count < MIN_SAMPLE or rent.count < MIN_SAMPLE:
        return None
    if not (sale.psf and rent.psf and sale.area and rent.area):
        return None
    if abs(rent.area / sale.area - 1) > 0.25:
        return None
    return rent.psf * 12 / sale.psf


def flat_type_yield(sale: Figure, rent: Figure) -> float | None:
    """Yield within one HDB flat type, whose rentals carry no floor area."""
    if sale.count < MIN_SAMPLE or rent.count < MIN_SAMPLE:
        return None
    return rent.amount * 12 / sale.amount if sale.amount and rent.amount else None


def rental_area_kind(size_sqft: float | None, area_bound: str | None = None) -> int:
    """URA publishes rental areas as bands, stored as midpoints such as 95 or 225 sqm.

    Open-ended bounds say nothing about the exact size and give no rent per square foot:
    open lower bounds (``<=30``, ``<=50``/``<50``, ``<=100``) return ``AREA_OPEN_LOW`` (3)
    while open upper bounds (``>300``) return ``AREA_OPEN_BAND`` (2).
    """
    if area_bound is not None:
        bound = area_bound.strip().lower()
        if bound == "open_low" or bound.startswith("<"):
            return AREA_OPEN_LOW
        if bound == "open_high" or bound.startswith(">"):
            return AREA_OPEN_BAND
        if bound == "band" or "-" in bound:
            return AREA_BAND
        if bound == "exact":
            return AREA_EXACT
    if size_sqft is None:
        return AREA_EXACT
    sqm = round(size_sqft / SQFT_PER_SQM, 1)
    if sqm in _OPEN_LOW_SQM:
        return AREA_OPEN_LOW
    if sqm > 100 and sqm % 100 == 0:
        return AREA_OPEN_BAND
    return AREA_BAND


def is_landed(property_type: str) -> bool:
    return _LANDED.match(property_type.lower()) is not None


def home_class(label: str | None, sources: Counter[str], types: Counter[str]) -> int | None:
    """Class from transactions first; the catalog label only when there are none."""
    total = sum(sources.values())
    if not total:
        return {"hdb": CLASS_HDB, "private": CLASS_CONDO, "landed": CLASS_LANDED}.get(label or "")
    if sum(n for s, n in sources.items() if s.startswith("HDB")) * 2 > total:
        return CLASS_HDB
    share = sum(n for t, n in types.items() if is_landed(t)) / total
    if share >= 0.8:
        return CLASS_LANDED
    return CLASS_CONDO if share <= 0.2 else CLASS_MIXED


def lease_end(tenures: Iterable[str | None], commence: int | None, years: int | None) -> int | None:
    """Year the lease ends, 0 for freehold, 9999 for 900 years or more, None if unknown.

    HDB sale records state the lease left on the day of that sale, which goes stale; that
    text never matches either accepted form and so is never used.
    """
    if commence and years:
        return LONG_LEASE if years >= 900 else commence + years
    found: Counter[int] = Counter()
    for text in tenures:
        if not text:
            continue
        if text.strip().lower() == "freehold":
            found[FREEHOLD] += 1
        elif m := _LEASE.match(text.strip()):
            term, start = int(m[1]), int(m[2])
            found[LONG_LEASE if term >= 900 else start + term] += 1
    return min(found, key=lambda k: (-found[k], k)) if found else None


def lease_left_months(text: str | None) -> int | None:
    m = _LEASE_LEFT.match((text or "").strip())
    return int(m[1]) * 12 + int(m[2] or 0) if m else None


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    x = (lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2)) * 111_320
    return math.hypot(x, (lat2 - lat1) * 110_574)


def as_points(points: Sequence[tuple[float, float]]) -> NDArray[np.float64]:
    return np.array(points, dtype=np.float64).reshape(-1, 2)


def distances_m(lat: float, lon: float, points: NDArray[np.float64]) -> NDArray[np.float64]:
    """The same distance as ``distance_m``, to many points at once."""
    x = (points[:, 1] - lon) * np.cos(np.radians((points[:, 0] + lat) / 2)) * 111_320
    return np.hypot(x, (points[:, 0] - lat) * 110_574)


def location_statuses(
    points: Sequence[tuple[float, float]], groups: Sequence[str], unsure: Sequence[bool]
) -> list[int]:
    """Verified, approximate or failed, judged against homes of the same district or town.

    ``unsure`` marks homes that only stand on a fallback point. They are never better than
    approximate, and do not vouch for others. A home whose district is unknown, or has too
    few homes to judge by, is approximate too.
    """
    members: dict[str, list[int]] = {}
    for i, group in enumerate(groups):
        if group and not unsure[i]:
            members.setdefault(group, []).append(i)
    known = {g: as_points([points[i] for i in ids]) for g, ids in members.items()}
    out: list[int] = []
    for i, (point, group) in enumerate(zip(points, groups, strict=True)):
        # A home finds itself at distance 0 when it is one of the known points.
        rank = NEIGHBOUR_RANK - 1 + (not unsure[i])
        others = known.get(group)
        if others is None or len(others) <= rank:
            out.append(LOCATION_APPROX)
            continue
        if float(np.sort(distances_m(point[0], point[1], others))[rank]) > NEIGHBOUR_LIMIT_M:
            out.append(LOCATION_FAILED)
        else:
            out.append(LOCATION_APPROX if unsure[i] else LOCATION_OK)
    return out


def by_year(
    txs: Sequence[Tx], years: Sequence[int], value: Callable[[Tx], float | None]
) -> list[tuple[float | None, int]]:
    buckets: dict[int, list[float]] = {}
    for t in txs:
        v = value(t)
        if v is not None:
            buckets.setdefault(t.month // 12, []).append(v)
    return [(median_of(buckets.get(y, [])), len(buckets.get(y, []))) for y in years]
