"""Builds the per-home products as plain, JSON-ready objects."""

from __future__ import annotations

import calendar
import math
import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

from main.home_products import rules
from main.home_products.blocks import (
    ON_BUILDING_M,
    SEARCH_M,
    SIGNAL_M,
    Block,
    ProjectChanges,
    lease_end_from_sales,
    number_and_street,
    split_blocks,
    split_projects,
    street_check,
)
from main.home_products.footprints import name_estates
from main.home_products.naming import display_name, id_exceptions, unique_ids, unit_type
from main.home_products.rules import (
    CLASS_HDB,
    LOCATION_APPROX,
    LOCATION_FAILED,
    LOCATION_OK,
    Figure,
    Tx,
    half_up,
)
from main.home_products.source import Row, Source, most_common
from main.services.hdb_towns import HDB_TOWN_CENTROIDS

if TYPE_CHECKING:
    from main.home_products.buildings import Buildings

SHARDS = 128
MARKETS = ("sale_hdb", "sale_private", "rent_hdb", "rent_private")

# Facility types exported into the optional lazy ``nearby_amenities`` product.
NEARBY_AMENITY_FACILITY_KINDS: dict[str, str] = {
    "hawker_centre": "hawker",
    "shopping_mall": "mall",
    "supermarket": "supermarket",
    "park": "park",
}
NEARBY_AMENITY_KINDS: frozenset[str] = frozenset(NEARBY_AMENITY_FACILITY_KINDS.values())

# The export repeats childcare as preschool, and station exits as stations.
REDUNDANT_SIGNALS = {"childcare", "train_station_exit"}
EXCLUDED_SIGNALS = REDUNDANT_SIGNALS | {"school_quality"}
SIGNAL_NAMES = {
    "centrality": "City centre",
    "eastie": "East side",
    "westerner": "West side",
    "northerner": "North side",
    "northeaster": "North-east side",
    "malaysian": "Causeway and Tuas checkpoints",
    "hawker_centre": "Hawker centres",
    "police_station": "Police stations",
    "sports_facility": "Sports facilities",
    "train_station": "MRT and LRT stations",
    "bus_stop": "Bus stops",
    "shopping_mall": "Shopping malls",
    "value_for_money": "Value for money",
}

# Where the collector puts a block it cannot find, so never a block's own place.
_TOWN_CENTRES = frozenset(HDB_TOWN_CENTROIDS.values())


@dataclass(slots=True)
class Home:
    row: Row
    name: str
    cls: int
    area: str
    alt: str
    lease_end: int | None
    sales: list[Tx]
    rents: list[Tx]
    tx_ids: list[int]
    lat: float
    lon: float
    # Where the catalog record stands, which is where its place scores were measured.
    origin: tuple[float, float]
    split: bool = False
    unsure: bool = False
    id: str = ""
    loc: int = 0


@dataclass(slots=True)
class Built:
    homes: list[Home]
    end_month: dict[str, int | None]
    first_month: dict[str, int | None]
    products: dict[str, Any]
    shards: list[dict[str, Any]]
    home_of_tx: dict[int, int]
    project_changes: ProjectChanges
    counts: dict[str, Any] = field(default_factory=dict)
    unlinked_projects: Counter[str] = field(default_factory=Counter)


def market_of(row: Row) -> str:
    kind = "rent" if row["rent_sgd"] else "sale"
    return f"{kind}_{'hdb' if row['source'].startswith('HDB') else 'private'}"


def expected_by(month: int | None) -> str | None:
    """Last day of the month two months after the latest published month."""
    if month is None:
        return None
    year, month0 = divmod(month + 2, 12)
    return date(year, month0 + 1, calendar.monthrange(year, month0 + 1)[1]).isoformat()


def flat_type(row: Row) -> str:
    text = (row.get("hdb_flat_type") or "").upper().replace("-", " ")
    return " ".join(text.split())


_RAW_BEDROOM_RE = re.compile(
    r"^([1-9][0-9]*)(\+)?(?:\s*-?\s*bedrooms?)?$", re.ASCII | re.IGNORECASE
)
_PROP_BEDROOM_RE = re.compile(
    r"(?:^|[\s,(/-])([1-9][0-9]*)(\+)?\s*-?\s*bedrooms?\b", re.ASCII | re.IGNORECASE
)


def _format_bedroom_value(raw: Any) -> str | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return f"{raw}-bedroom" if raw > 0 else None
    if isinstance(raw, float):
        if math.isfinite(raw) and raw > 0 and raw.is_integer():
            return f"{int(raw)}-bedroom"
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if m := _RAW_BEDROOM_RE.match(text):
            return f"{int(m[1])}{m[2] or ''}-bedroom"
        if m := _PROP_BEDROOM_RE.search(text):
            return f"{int(m[1])}{m[2] or ''}-bedroom"
    return None


def _private_unit_type(row: Row, *, is_rent: bool) -> str:
    parsed = unit_type(row["property_type"])
    if rules.bedroom_bucket(parsed) is not None or not is_rent:
        return parsed
    if m := _PROP_BEDROOM_RE.search(parsed):
        return f"{int(m[1])}{m[2] or ''}-bedroom"
    raw_beds = row.get("bedrooms")
    if raw_beds is None or (isinstance(raw_beds, str) and not raw_beds.strip()):
        raw_beds = row.get("noOfBedRoom")
    if formatted := _format_bedroom_value(raw_beds):
        return formatted
    return parsed


def to_tx(row: Row) -> Tx:
    is_rent = bool(row["rent_sgd"])
    hdb = row["source"].startswith("HDB")
    size = row["size_sqft"]
    return Tx(
        month=rules.month_index(row["contract_date"]),
        is_rent=is_rent,
        amount=round(row["rent_sgd"] if is_rent else row["price_sgd"]),
        area=round(size) if size else None,
        area_kind=(
            rules.rental_area_kind(size, row.get("area_bound"))
            if is_rent and not hdb
            else rules.AREA_EXACT
        ),
        floor=(row["floor_level"] or "").lower().replace(" to ", "-"),
        unit_type=flat_type(row) if hdb else _private_unit_type(row, is_rent=is_rent),
    )


def area_name(row: Row) -> str:
    text = (row["district"] or "").strip()
    if not text:
        return ""
    if row["source"].startswith("HDB"):
        text = "Central Area" if text == "CENTRAL" else text.title()
        return text
    return f"D{text.zfill(2)}"


def _alt(rows: list[Row], cls: int) -> str:
    if cls == CLASS_HDB:
        return ""
    return display_name(most_common(Counter(r["address"] for r in rows if r["address"])))


def _content_order(row: Row) -> tuple[Any, ...]:
    """Source order must not matter, so ties are broken by the transaction's content."""
    is_rent = bool(row["rent_sgd"])
    hdb = row["source"].startswith("HDB")
    return (
        row["contract_date"],
        row["rent_sgd"] or row["price_sgd"],
        row["size_sqft"] or 0,
        row["floor_level"] or "",
        row["property_type"],
        flat_type(row) if hdb else _private_unit_type(row, is_rent=is_rent),
    )


def _home(block: Block, cls: int) -> Home:
    row, rows = block.record, sorted(block.rows, key=_content_order, reverse=True)
    txs = [to_tx(r) for r in rows]
    if cls == CLASS_HDB and block.split:
        lease = lease_end_from_sales(rows)
    else:
        tenures = [] if cls == CLASS_HDB else [r["tenure"] for r in rows]
        lease = (
            rules.lease_end(tenures, None, None)
            if block.split
            else rules.lease_end(
                [None if cls == CLASS_HDB else row["tenure"], *tenures],
                row["lease_commence_year"],
                row["lease_total_years"],
            )
        )
        if cls == CLASS_HDB and lease is None:
            lease = lease_end_from_sales(rows)
    return Home(
        row=row,
        name=block.name,
        cls=cls,
        area=most_common(Counter(a for r in rows if (a := area_name(r)))),
        alt=_alt(rows, cls),
        lease_end=lease,
        sales=[t for t in txs if not t.is_rent],
        rents=[t for t in txs if t.is_rent],
        tx_ids=[r["transaction_id"] for r in rows],
        lat=block.point[0],
        lon=block.point[1],
        origin=(row["lat"], row["lon"]),
        split=block.split,
        unsure=not block.point_known,
    )


def _mark_borrowed_points(homes: list[Home]) -> set[int]:
    """Private projects standing on one identical point cannot all be there.

    None keeps a verified place. Returns those with no confirmed home of their district near it.
    """
    names: defaultdict[tuple[float, float], set[str]] = defaultdict(set)
    for h in homes:
        if h.cls != CLASS_HDB and not h.unsure:
            names[h.lat, h.lon].add(h.name)
    borrowed = [
        i
        for i, h in enumerate(homes)
        if len(names.get((h.lat, h.lon), ())) > 1 and h.cls != CLASS_HDB
    ]
    taken = set(borrowed)
    known = [
        h for i, h in enumerate(homes) if h.cls != CLASS_HDB and not h.unsure and i not in taken
    ]
    places = rules.as_points([(h.lat, h.lon) for h in known])
    elsewhere: set[int] = set()
    for i in borrowed:
        h = homes[i]
        h.unsure = True
        if known:
            metres = rules.distances_m(h.lat, h.lon, places)
            nearest = set(metres.argsort(kind="stable")[: rules.NEIGHBOUR_RANK].tolist())
            around = {k.area for n, k in enumerate(known) if n in nearest or metres[n] <= 1000}
            if h.area not in around:
                elsewhere.add(i)
    return elsewhere


def _locate(homes: list[Home], buildings: Buildings | None) -> int:
    """Sets every home's location status; returns how many shared points were resolved."""
    shared = Counter((h.lat, h.lon) for h in homes if h.cls == CLASS_HDB and not h.unsure)
    for h in homes:
        fallback = shared[h.lat, h.lon] > 1 or (h.lat, h.lon) in _TOWN_CENTRES
        h.unsure = h.unsure or (h.cls == CLASS_HDB and fallback)
    elsewhere = _mark_borrowed_points(homes)
    resolved = 0
    if buildings:
        _set_statuses(homes)
        trusted = [h for h in homes if h.cls == CLASS_HDB and h.loc == LOCATION_OK]
        fits = street_check([h.name for h in trusted], [(h.lat, h.lon) for h in trusted])
        for h in homes:
            # Private transactions name a street but no house number, so nothing to look up.
            if not h.unsure or h.cls != CLASS_HDB:
                continue
            place = buildings.address_near(number_and_street(h.name)[0], h.lat, h.lon, SEARCH_M)
            if place and fits(h.name, place):
                nearest = buildings.nearest(*place)
                if nearest and nearest[1] <= ON_BUILDING_M:
                    (h.lat, h.lon), h.unsure = place, False
                    resolved += not h.split
    _set_statuses(homes)
    for i in elsewhere:
        homes[i].loc = LOCATION_FAILED
    return resolved


def _set_statuses(homes: list[Home]) -> None:
    statuses = rules.location_statuses(
        [(h.lat, h.lon) for h in homes], [h.area for h in homes], [h.unsure for h in homes]
    )
    for home, status in zip(homes, statuses, strict=True):
        # A merged HDB record holds neighbouring blocks, but a private one holds another
        # project entirely, so its point says nothing about where the split-off home is.
        elsewhere = home.split and home.unsure and home.cls != CLASS_HDB
        home.loc = LOCATION_FAILED if elsewhere else status


def make_homes(
    source: Source, buildings: Buildings | None = None
) -> tuple[list[Home], dict[str, int], ProjectChanges]:
    by_property: defaultdict[Any, list[Row]] = defaultdict(list)
    for row in source.transactions:
        by_property[row["property_id"]].append(row)
    hdb: list[tuple[Row, list[Row]]] = []
    private: list[tuple[Row, list[Row]]] = []
    for row in source.residential:
        rows = by_property.get(row["property_id"], [])
        (hdb if _class_of(row, rows) == CLASS_HDB else private).append((row, rows))
    projects, changes = split_projects(private)
    homes = [_home(b, CLASS_HDB) for b in split_blocks(hdb)]
    excluded = 0
    for block in projects:
        cls = _class_of(block.record, block.rows)
        if cls is None:
            excluded += 1
        else:
            homes.append(_home(block, cls))
    homes.sort(key=lambda h: (h.name.lower(), h.name, h.lat, h.lon, h.cls))
    for home, ident in zip(homes, unique_ids([h.name for h in homes]), strict=True):
        home.id = ident
    homes.sort(key=lambda h: h.id)
    resolved = _locate(homes, buildings)
    estates = name_estates(homes, buildings) if buildings else 0
    split = Counter(h.loc for h in homes if h.split)
    return (
        homes,
        {
            "excluded_unclassed": excluded,
            "homes_split": split.total(),
            "homes_split_private": sum(h.split and h.cls != CLASS_HDB for h in homes),
            "split_located": split[LOCATION_OK],
            "split_approx": split[LOCATION_APPROX],
            "split_failed": split[LOCATION_FAILED],
            "shared_located": resolved,
            "estates_named": estates,
            "tx_moved_private": changes.moved.total(),
            "tx_kept_spelling_private": changes.kept.total(),
        },
        changes,
    )


def _class_of(record: Row, rows: list[Row]) -> int | None:
    return rules.home_class(
        record["property_class"],
        Counter(r["source"] for r in rows),
        Counter(r["property_type"] for r in rows),
    )


def make_stations(transit: Row) -> list[Row]:
    merged: dict[str, list[Row]] = {}
    for s in transit["stations"]:
        if s["status"] == "operational":
            merged.setdefault(s["name"], []).append(s)
    return [
        {
            "name": name,
            "lat": round(sum(s["lat"] for s in group) / len(group), 5),
            "lon": round(sum(s["lon"] for s in group) / len(group), 5),
            "codes": sorted({s["station_code"] for s in group if s["station_code"]}),
            "lines": sorted({line["line_name"] for s in group for line in s["lines"]}),
        }
        for name, group in sorted(merged.items())
    ]


def figures(cls: int, sales: list[Tx], rents: list[Tx], end: dict[str, int | None]) -> Row:
    """Every published figure of one home, from nothing but its transactions."""
    hdb = cls == CLASS_HDB
    sale_end, rent_end = (end[f"{k}_{'hdb' if hdb else 'private'}"] for k in ("sale", "rent"))
    sale, rent = rules.figure(sales, sale_end), rules.figure(rents, rent_end)
    move = rules.change(sales, sale_end)
    windows = (rules.current_window(sales, sale_end)[0], rules.current_window(rents, rent_end)[0])
    gross = _hdb_yield(sales, rents, end) if hdb else rules.private_yield(sale, rent)
    return {
        "psf": half_up(sale.psf),
        "price": half_up(sale.amount),
        "sale_n": sale.count,
        "sale_w": sale.window,
        "sale_area": half_up(sale.area),
        "rent": half_up(rent.amount),
        "rent_psf": half_up(rent.psf, 2),
        "rent_n": rent.count,
        "rent_w": rent.window,
        "rent_area": half_up(rent.area),
        "chg": half_up(move.value, 3),
        "chg_n0": move.before,
        "chg_n1": move.after,
        "chg_mix": int(move.mix_changed),
        "yld": half_up(gross, 4),
        "mixed": int(hdb and any(_combines_types(w) for w in windows)),
    }


def _combines_types(txs: list[Tx]) -> bool:
    types = {t.unit_type for t in txs}
    return len(types) > 1 or "" in types


def _type_figures(
    sales: list[Tx], rents: list[Tx], kind: str, end: dict[str, int | None]
) -> tuple[Figure, Figure]:
    return (
        rules.figure([t for t in sales if t.unit_type == kind], end["sale_hdb"]),
        rules.figure([t for t in rents if t.unit_type == kind], end["rent_hdb"]),
    )


def _hdb_yield(sales: list[Tx], rents: list[Tx], end: dict[str, int | None]) -> float | None:
    """Yield of the flat type with the most evidence; types are never combined."""
    best: tuple[int, float] | None = None
    for kind in sorted({t.unit_type for t in sales} - {""}):
        sale, rent = _type_figures(sales, rents, kind, end)
        value, evidence = rules.flat_type_yield(sale, rent), min(sale.count, rent.count)
        if value is not None and (best is None or evidence > best[0]):
            best = (evidence, value)
    return best[1] if best else None


def _index(
    homes: list[Home],
    stations: list[Row],
    schools: list[tuple[float, float]],
    end: dict[str, int | None],
) -> Row:
    cols: defaultdict[str, list[Any]] = defaultdict(list)
    station_points = rules.as_points([(s["lat"], s["lon"]) for s in stations])
    school_points = rules.as_points(schools)
    for h in homes:
        lat, lon = h.lat, h.lon
        place: Row = {"station": None, "station_m": None, "pri1": None, "pri2": None}
        if h.loc != LOCATION_FAILED and stations:
            metres = rules.distances_m(lat, lon, station_points)
            nearest = int(metres.argmin())
            to_schools = rules.distances_m(lat, lon, school_points)
            place = {
                "station": nearest,
                "station_m": rules.nearest_ten(float(metres[nearest])),
                "pri1": int((to_schools <= 1000).sum()),
                "pri2": int(((to_schools > 1000) & (to_schools <= 2000)).sum()),
            }
        record = {
            "name": display_name(h.name),
            "alt": h.alt,
            "cls": h.cls,
            "area": h.area,
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "loc": h.loc,
            "lease_end": h.lease_end,
            **figures(h.cls, h.sales, h.rents, end),
            **place,
        }
        for key, value in record.items():
            cols[key].append(value)
    ids = id_exceptions(cols["name"], [h.id for h in homes])
    return {
        "version": 1,
        "end_month": end,
        "stations": stations,
        "homes": {"id": ids, **cols},
    }


def _signals(homes: list[Home], signals: Row) -> Row:
    def key(name: str) -> str:
        return "".join(c for c in name.lower() if c.isalnum())

    scores = {i["project_key"]: i["signals"] for i in signals["items"]}
    meta = {m["code"]: m for m in signals["dimension_metadata"]}
    codes = [d for d in signals["dimensions"] if d not in EXCLUDED_SIGNALS and d in meta]

    def scores_of(h: Home) -> Row:
        """Scores are measured at the record's point, so they only hold close to it."""
        if rules.distance_m(h.lat, h.lon, *h.origin) > SIGNAL_M:
            return {}
        found = scores.get(key(h.row["canonical_name"]), {})
        # Value for money comes from sales, so it survives a failed location on an unsplit home,
        # but a split home must never inherit a parent record's value_for_money score.
        failed = h.loc == LOCATION_FAILED
        return {
            c: v
            for c, v in found.items()
            if (not failed or c == "value_for_money")
            and not (h.split and c == "value_for_money")
        }

    rows = [scores_of(h) for h in homes]
    return {
        "version": 1,
        "dims": [
            {
                "code": c,
                "name": SIGNAL_NAMES.get(c, meta[c]["display_name"]),
                "tip": meta[c]["tooltip"],
            }
            for c in codes
        ],
        "scores": [
            [half_up(r[c] * 100) if r.get(c) is not None else None for r in rows] for c in codes
        ],
    }


def _yearly(groups: list[tuple[list[Tx], list[Tx]]], years: list[int]) -> Row:
    out: Row = {"psf": [], "psf_n": [], "rent": [], "rent_n": []}
    sale = [rules.by_year(s, years, lambda t: t.psf) for s, _ in groups]
    rent = [rules.by_year(r, years, lambda t: float(t.amount)) for _, r in groups]
    for y in range(len(years)):
        for key, series in (("psf", sale), ("rent", rent)):
            out[key].append([half_up(s[y][0]) for s in series])
            out[f"{key}_n"].append([s[y][1] for s in series])
    return out


def _flat_types(homes: list[Home], end: dict[str, int | None], years: list[int]) -> Row | None:
    by_type: defaultdict[str, list[int]] = defaultdict(list)
    for i, h in enumerate(homes):
        if h.cls == CLASS_HDB:
            for kind in {t.unit_type for t in (*h.sales, *h.rents)} - {""}:
                by_type[kind].append(i)
    if not by_type:
        return None
    out: Row = {"version": 1, "types": sorted(by_type), "by_type": {}}
    for kind in out["types"]:
        members = sorted(by_type[kind])
        cols: defaultdict[str, list[Any]] = defaultdict(list)
        cols["homes"] = list(members)
        groups = []
        for i in members:
            sales = [t for t in homes[i].sales if t.unit_type == kind]
            rents = [t for t in homes[i].rents if t.unit_type == kind]
            groups.append((sales, rents))
            sale, rent = _type_figures(sales, rents, kind, end)
            move = rules.change(sales, end["sale_hdb"])
            for key, value in {
                "psf": half_up(sale.psf),
                "price": half_up(sale.amount),
                "sale_n": sale.count,
                "sale_w": sale.window,
                "sale_area": half_up(sale.area),
                "rent": half_up(rent.amount),
                "rent_n": rent.count,
                "rent_w": rent.window,
                "chg": half_up(move.value, 3),
                "chg_n0": move.before,
                "chg_n1": move.after,
                "chg_mix": int(move.mix_changed),
                "yld": half_up(rules.flat_type_yield(sale, rent), 4),
            }.items():
                cols[key].append(value)
        out["by_type"][kind] = {**cols, "years": _yearly(groups, years)}
    return out


def _shards(homes: list[Home]) -> list[Row]:
    shards: list[Row] = [{} for _ in range(SHARDS)]
    for i, h in enumerate(homes):
        txs = sorted((*h.sales, *h.rents), key=lambda t: (-t.month, t.is_rent))
        shards[i % SHARDS][str(i)] = {
            "m": [t.month for t in txs],
            "k": [int(t.is_rent) for t in txs],
            "a": [t.amount for t in txs],
            "z": [t.area for t in txs],
            "b": [t.area_kind for t in txs],
            "f": [t.floor for t in txs],
            "t": [t.unit_type for t in txs],
        }
    return shards


def _transit(transit: Row) -> Row:
    features: list[Row] = []
    for line in transit["lines"]:
        parts = [
            s["path"]
            if len(s["path"] or []) > 1
            else [[s["start_lon"], s["start_lat"]], [s["end_lon"], s["end_lat"]]]
            for s in line["segments"]
        ]
        features.append(
            {
                "type": "Feature",
                "properties": {"c": line["color_hex"], "n": line["name"]},
                "geometry": {"type": "MultiLineString", "coordinates": parts},
            }
        )
    seen: set[str] = set()
    for s in transit["stations"]:
        if s["name"] in seen or s["status"] != "operational":
            continue
        seen.add(s["name"])
        colour = s["lines"][0]["color_hex"] if s["lines"] else None
        features.append(
            {
                "type": "Feature",
                "properties": {"n": s["name"], "c": colour, "x": bool(s["is_interchange"])},
                "geometry": {"type": "Point", "coordinates": [s["lon"], s["lat"]]},
            }
        )
    return {"type": "FeatureCollection", "features": features}


def _nearby_amenities(amenities: Sequence[Row]) -> Row | None:
    """Deduplicated named Singapore neighbourhood amenities for lazy map context."""
    candidates: list[tuple[str, str, float, float]] = []
    for a in amenities:
        kind = NEARBY_AMENITY_FACILITY_KINDS.get(str(a.get("facility_type") or ""))
        if kind is None:
            continue
        raw_name = a.get("name")
        if not isinstance(raw_name, str):
            continue
        clean_name = " ".join(raw_name.split())
        if not clean_name:
            continue
        lat, lon = a.get("lat"), a.get("lon")
        if (
            not isinstance(lat, (int, float))
            or not isinstance(lon, (int, float))
            or not rules.is_sg_coord(lat, lon)
        ):
            continue
        candidates.append((kind, clean_name, round(float(lat), 5), round(float(lon), 5)))
    candidates.sort()
    seen: set[tuple[str, str, float, float]] = set()
    items: list[Row] = []
    for kind, name, lat5, lon5 in candidates:
        dedup_key = (kind, name.casefold(), lat5, lon5)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        items.append({"name": name, "kind": kind, "lat": lat5, "lon": lon5})
    if not items:
        return None
    return {"version": 1, "items": items}


def _rent_slices(homes: list[Home], end: dict[str, int | None]) -> Row | None:
    """Optional lazy product: 12-month rent change per home + private bedroom rental slices."""
    rchg: list[float | None] = []
    rchg_n0: list[int] = []
    rchg_n1: list[int] = []
    rchg_mix: list[int] = []
    has_rent_change = False

    by_bucket: dict[str, list[tuple[int, Figure]]] = {b: [] for b in rules.BEDROOM_BUCKETS}
    rent_private_end = end["rent_private"]
    rent_hdb_end = end["rent_hdb"]

    for i, h in enumerate(homes):
        rent_end = rent_hdb_end if h.cls == CLASS_HDB else rent_private_end
        move = rules.rent_change(h.rents, rent_end)
        val = half_up(move.value, 3)
        if val is not None:
            has_rent_change = True
        rchg.append(float(val) if val is not None else None)
        rchg_n0.append(move.before)
        rchg_n1.append(move.after)
        rchg_mix.append(int(move.mix_changed))

        if h.cls != CLASS_HDB and h.rents:
            grouped: defaultdict[str, list[Tx]] = defaultdict(list)
            for t in h.rents:
                if t.amount <= 0:
                    continue
                bucket = rules.bedroom_bucket(t.unit_type)
                if bucket is not None:
                    grouped[bucket].append(t)
            for bucket in rules.BEDROOM_BUCKETS:
                txs = grouped.get(bucket)
                if not txs:
                    continue
                fig = rules.figure(txs, rent_private_end)
                if fig.count > 0:
                    by_bucket[bucket].append((i, fig))

    bedrooms: dict[str, Row] = {}
    for bucket in rules.BEDROOM_BUCKETS:
        entries = by_bucket[bucket]
        if not entries:
            continue
        bedrooms[bucket] = {
            "i": [i for i, _ in entries],
            "rent": [half_up(fig.amount) for _, fig in entries],
            "rpsf": [half_up(fig.psf, 2) for _, fig in entries],
            "n": [fig.count for _, fig in entries],
            "win": [fig.window for _, fig in entries],
            "area": [half_up(fig.area) for _, fig in entries],
        }

    if not has_rent_change and not bedrooms:
        return None
    return {
        "version": 1,
        "rent_change": {
            "rchg": rchg,
            "rchg_n0": rchg_n0,
            "rchg_n1": rchg_n1,
            "rchg_mix": rchg_mix,
        },
        "bedrooms": bedrooms,
    }


def _unit_transactions(
    homes: list[Home], end: dict[str, int | None], *, is_rent: bool
) -> Row | None:
    """Optional lazy CSR table of latest-36m transactions for post-filter unit-slice medians."""
    hdb_end = end["rent_hdb" if is_rent else "sale_hdb"]
    priv_end = end["rent_private" if is_rent else "sale_private"]

    per_home: list[tuple[bool, int, list[Tx]]] = []
    hdb_types: set[str] = set()
    total = 0
    for h in homes:
        is_hdb = h.cls == CLASS_HDB
        end_m = hdb_end if is_hdb else priv_end
        txs = h.rents if is_rent else h.sales
        if end_m is None or not txs:
            per_home.append((is_hdb, 0, []))
            continue
        in_win = rules.in_window(txs, end_m, rules.LONG_WINDOW)
        if is_hdb:
            for t in in_win:
                if t.unit_type:
                    hdb_types.add(t.unit_type)
        per_home.append((is_hdb, end_m, in_win))
        total += len(in_win)

    if total == 0:
        return None

    types = ["", *sorted(hdb_types)]
    type_idx = {kind: idx for idx, kind in enumerate(types)}
    off: list[int] = [0]
    w: list[int] = []
    z: list[int] = []
    b: list[int] = []
    a: list[int] = []
    ti: list[int] = []
    for is_hdb, end_m, in_win in per_home:
        for t in in_win:
            w.append(1 if end_m - t.month < rules.SHORT_WINDOW else 0)
            z.append(t.area if t.area else 0)
            b.append(t.area_kind)
            a.append(t.amount)
            ti.append(type_idx[t.unit_type] if is_hdb and t.unit_type else 0)
        off.append(len(a))

    return {
        "version": 1,
        "homes": len(homes),
        "types": types,
        "off": off,
        "w": w,
        "z": z,
        "b": b,
        "a": a,
        "ti": ti,
    }


def build(source: Source, buildings: Buildings | None = None) -> Built:
    first: dict[str, int | None] = dict.fromkeys(MARKETS)
    last: dict[str, int | None] = dict.fromkeys(MARKETS)
    for row in source.transactions:
        market, month = market_of(row), rules.month_index(row["contract_date"])
        lowest, highest = first[market], last[market]
        first[market] = month if lowest is None else min(lowest, month)
        last[market] = month if highest is None else max(highest, month)
    homes, made, changes = make_homes(source, buildings)
    home_of_tx = {tx: i for i, h in enumerate(homes) for tx in h.tx_ids}
    catalogued = {r["property_id"] for r in source.residential}
    unlinked: Counter[str] = Counter()
    unlinked_projects: Counter[str] = Counter()
    for row in source.transactions:
        if row["transaction_id"] not in home_of_tx:
            project_name = " ".join(str(row.get("project") or "").split()) or "<unnamed>"
            unlinked_projects[project_name] += 1
            if row["property_id"] in catalogued:
                unlinked["home_excluded"] += 1
            elif "HOUSING DEVELOPMENT" in row["project"].upper():
                unlinked["project_not_named"] += 1
            else:
                unlinked["no_location"] += 1
    known = [m for m in (*first.values(), *last.values()) if m is not None]
    years = list(range(min(known) // 12, max(known) // 12 + 1)) if known else []
    schools = [
        (a["lat"], a["lon"])
        for a in source.amenities
        if a["facility_type"] == "primary_school"
        and a.get("lat") is not None
        and a.get("lon") is not None
    ]
    primary_schools = sorted(
        (
            {
                "name": clean_name,
                "lat": round(float(a["lat"]), 5),
                "lon": round(float(a["lon"]), 5),
            }
            for a in source.amenities
            if a["facility_type"] == "primary_school"
            and isinstance(a.get("name"), str)
            and (clean_name := a["name"].strip())
            and a.get("lat") is not None
            and a.get("lon") is not None
            and not isinstance(a.get("lat"), bool)
            and not isinstance(a.get("lon"), bool)
        ),
        key=lambda s: (s["name"], s["lat"], s["lon"]),
    )
    products: dict[str, Any] = {
        "home_index": _index(homes, make_stations(source.transit), schools, last),
        "home_signals": _signals(homes, source.signals),
        "home_trends": {
            "version": 1,
            "years": years,
            "first_month": first,
            "last_month": last,
            **_yearly([(h.sales, h.rents) for h in homes], years),
        },
        "transit": _transit(source.transit),
    }
    if primary_schools:
        products["primary_schools"] = {"version": 1, "schools": primary_schools}
    if nearby_amenities := _nearby_amenities(source.amenities):
        products["nearby_amenities"] = nearby_amenities
    if flat := _flat_types(homes, last, years):
        products["home_flat_types"] = flat
    if rent_slices := _rent_slices(homes, last):
        products["home_rent_slices"] = rent_slices
    if unit_sale := _unit_transactions(homes, last, is_rent=False):
        products["home_unit_sale"] = unit_sale
    if unit_rent := _unit_transactions(homes, last, is_rent=True):
        products["home_unit_rent"] = unit_rent
    status = Counter(h.loc for h in homes)
    return Built(
        homes=homes,
        end_month=last,
        first_month=first,
        products=products,
        shards=_shards(homes),
        home_of_tx=home_of_tx,
        project_changes=changes,
        counts={
            "homes": len(homes),
            **made,
            "location_ok": status[0],
            "location_approx": status[1],
            "location_failed": status[2],
            "tx_total": len(source.transactions),
            "tx_unlinked": dict(sorted(unlinked.items())),
            "footprints_inside": 0,
            "footprints_near": 0,
            "footprints_site": 0,
            "footprints_none": len(homes),
            "footprints_more_blocks": 0,
        },
        unlinked_projects=unlinked_projects,
    )
