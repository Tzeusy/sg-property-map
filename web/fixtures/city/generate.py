"""Writes the small invented city the tests and scripted journeys run on.

Run ``uv run python web/fixtures/city/generate.py`` after changing it. Names, prices and
people are invented; only the town and district names are real.
"""

from __future__ import annotations

import json
import random
from itertools import pairwise
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parent
AS_OF = "2026-07-21"
SQM = 10.7639
RNG = random.Random(20260721)
Row = dict[str, Any]

transactions: list[Row] = []
residential: list[Row] = []


def month(back: int, last: tuple[int, int] = (2026, 7)) -> str:
    index = last[0] * 12 + last[1] - 1 - back
    return f"{index // 12}-{index % 12 + 1:02d}-01"


def home(
    name: str,
    lat: float,
    lon: float,
    label: str | None,
    start: int | None = None,
    term: int | None = None,
    tenure: str | None = None,
) -> int:
    ident = 100 + len(residential)
    residential.append(
        {
            "property_id": ident,
            "canonical_name": name,
            "address": None,
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "district": None,
            "property_class": label,
            "tenure": tenure,
            "lease_commence_year": start,
            "lease_total_years": term,
        }
    )
    return ident


def tx(
    ident: int,
    name: str,
    source: str,
    date: str,
    district: str,
    kind: str,
    amount: int,
    sqft: float | None,
    floor: str | None = None,
    flat: str | None = None,
    address: str | None = None,
) -> None:
    rent = amount < 40_000
    row = {
        "transaction_id": 1 + len(transactions),
        "property_id": ident,
        "project": name,
        "address": address,
        "source": source,
        "contract_date": date,
        "district": district,
        "property_type": kind,
        "price_sgd": None if rent else amount,
        "rent_sgd": amount if rent else None,
        "size_sqft": round(sqft, 2) if sqft else None,
        "floor_level": floor,
        "tenure": None,
    }
    if source.startswith("HDB"):
        row["hdb_flat_type"] = flat
    transactions.append(row)


FLATS = {
    "3 ROOM": (67, 390_000, 2_400),
    "4 ROOM": (92, 560_000, 3_100),
    "5 ROOM": (115, 700_000, 3_600),
}


def hdb_sale(ident: int, name: str, town: str, back: int, flat: str) -> None:
    sqm, price, _ = FLATS[flat]
    price = round(price * (1 - back * 0.004) * RNG.uniform(0.94, 1.06), -3)
    tx(
        ident,
        name,
        "HDB Resale",
        month(back),
        town,
        "buy",
        int(price),
        sqm * SQM,
        RNG.choice(["01 TO 03", "04 TO 06", "10 TO 12"]),
        flat,
    )


def hdb_rent(ident: int, name: str, town: str, back: int, flat: str) -> None:
    # The latest HDB rentals are from 2025-12, so this source is out of date.
    rent = round(FLATS[flat][2] * RNG.uniform(0.94, 1.06), -1)
    tx(
        ident,
        name,
        "HDB Rental",
        month(back, (2025, 12)),
        town,
        "rent",
        int(rent),
        None,
        None,
        flat,
    )


def private(
    ident: int,
    name: str,
    district: str,
    psf: float,
    sqft: int,
    sales: list[int],
    rents: list[int],
    kind: str = "condo",
    bedrooms: int = 2,
    band: float | None = None,
    address: str | None = None,
) -> None:
    for back in sales:
        area = sqft * RNG.uniform(0.95, 1.05)
        tx(
            ident,
            name,
            "URA",
            month(back),
            district,
            kind,
            round(area * psf * (1 - back * 0.003) * RNG.uniform(0.97, 1.03)),
            area,
            "06 TO 10" if kind == "condo" else None,
            address=address,
        )
    for back in rents:
        rental_kind = kind if kind != "condo" else f"non-landed properties {bedrooms} bedroom"
        middle = band or round((sqft / SQM - 5) / 10) * 10 + 5
        tx(
            ident,
            name,
            "URA",
            month(back + 1),
            district,
            rental_kind,
            min(39_000, int(round(sqft * psf * 0.0028 * RNG.uniform(0.95, 1.05), -2))),
            middle * SQM,
            address=address,
        )


def hdb_blocks() -> None:
    towns = (
        ("TOA PAYOH", "SAMPLE LOR 1", 1.3340, 103.8490, 101),
        ("BISHAN", "SAMPLE ST 22", 1.3510, 103.8480, 201),
    )
    for town, street, lat, lon, first in towns:
        for n in range(17):
            name = f"{first + n} {street}"
            at = (lat + n // 5 * 0.0011, lon + n % 5 * 0.0011)
            start, term = (1975 + n, 99)
            if town == "BISHAN" and n in (3, 4):
                at = (1.3550, 103.8470)  # two blocks on one fallback point
            if town == "BISHAN" and n == 16:
                at = (1.4400, 103.7860)  # placed in another town
            ident = home(name, *at, "hdb", start, term, "61 years 04 months")
            if n == 15:  # nothing recent enough for a figure
                hdb_sale(ident, name, town, 60, "4 ROOM")
                continue
            if n == 14:  # too few in 12 months, enough in 36
                for back in (2, 7, 16, 25, 33):
                    hdb_sale(ident, name, town, back, "4 ROOM")
                continue
            if n == 13:  # rentals only
                for back in (0, 3, 8):
                    hdb_rent(ident, name, town, back, "3 ROOM")
                continue
            if n == 0:  # full evidence for two flat types, with a change in each
                for flat in ("3 ROOM", "5 ROOM"):
                    for back in (0, 4, 9, 13, 17, 22):
                        hdb_sale(ident, name, town, back, flat)
                    for back in (0, 2, 6):
                        hdb_rent(ident, name, town, back, flat)
                continue
            flat = list(FLATS)[n % 3]
            for back in (1, 5, 10, 30, 52):
                hdb_sale(ident, name, town, back, flat)
            for back in (0, 5, 9):
                hdb_rent(ident, name, town, back, flat)


def private_homes() -> None:
    plain = [
        "MAPLE GARDENS",
        "RIVERWALK SUITES",
        "THE FERNERY",
        "CEDAR HEIGHTS",
        "LUMEN PARK",
        "ORCHID MANSIONS",
        "KITE HILL",
        "HARBOUR LANE RESIDENCES",
        "WREN COURT",
        "@ TWIN PINES",
    ]
    for n, name in enumerate(plain):
        district = "12" if n % 2 else "20"
        lat, lon = (1.3310, 103.8560) if n % 2 else (1.3480, 103.8555)
        ident = home(
            name,
            lat + n * 0.0006,
            lon + n % 3 * 0.0012,
            "private",
            1995 + n,
            99,
            f"99 yrs lease commencing from {1995 + n}",
        )
        private(
            ident,
            name,
            district,
            1500 + n * 110,
            700 + n * 60,
            [0, 3, 8, 13, 18, 23, 40],
            [0, 4, 9, 20],
            bedrooms=1 + n % 4,
            address=f"SAMPLE RISE {n + 1}",
        )

    name = 'O\'BRIEN "QUOTED" <b>BOLD</b> CAFÉ 花园'
    ident = home(name, 1.3335, 103.8600, "private", tenure="Freehold")
    private(ident, name, "12", 2100, 850, [1, 4, 6, 12, 15, 19], [1, 3, 5])
    name = "SKYLINE ONE"
    ident = home(name, 1.3300, 103.8590, "private", tenure="Freehold")
    private(ident, name, "12", 6200, 4300, [2, 5, 11], [2, 6, 8], bedrooms=5, band=300)
    name = "LONG LEASE LODGE"
    ident = home(name, 1.3495, 103.8590, "private", 1885, 999, "999 yrs lease commencing from 1885")
    private(ident, name, "20", 1900, 1000, [3, 20], [2, 4, 7])
    name = "TOWER WITHOUT TENURE"
    ident = home(name, 1.3500, 103.8600, "private")
    private(ident, name, "20", 1700, 900, [], [0, 2, 5, 8])
    name = "MISPLACED RESIDENCES"
    ident = home(name, 1.4310, 103.7000, "private", 2005, 99)
    private(ident, name, "12", 1800, 900, [0, 2, 6, 14, 16, 18], [1, 2, 3])
    name = "UNEVEN SIZES"
    ident = home(name, 1.3490, 103.8615, "private", 2010, 99)
    private(ident, name, "20", 1800, 1400, [1, 2, 3], [1, 2, 3], band=55)
    for name in ("THE OAK", "THE-OAK"):  # two names, one readable identifier
        ident = home(name, 1.3320 + len(residential) * 0.00002, 103.8620, "private", 2000, 99)
        private(ident, name, "12", 1600, 800, [2, 6], [])

    name = "SAMPLE GARDEN ESTATE"  # landed by its transactions, whatever its label says
    ident = home(name, 1.3530, 103.8620, "private", tenure="Freehold")
    private(ident, name, "20", 2300, 1900, [1, 3, 7, 14, 17, 21], [2, 5, 8], "terrace house")
    name = "MIXED CORNER ESTATE"
    ident = home(name, 1.3540, 103.8630, "private", tenure="Freehold")
    private(ident, name, "20", 2000, 1800, [2, 6, 9], [], "semi-detached house")
    private(ident, name, "20", 1800, 900, [1, 4], [1, 3])
    name = "LANDED BY LABEL"
    home(name, 1.3525, 103.8640, "landed", tenure="Freehold")
    home("RECORD WITHOUT EVIDENCE", 1.3400, 103.8600, None)


def unlinked() -> None:
    for back in (0, 5, 9):
        tx(
            9001,
            "LANDED HOUSING DEVELOPMENT",
            "URA",
            month(back),
            "20",
            "terrace house",
            4_200_000,
            1900,
        )
    for back in (1, 2):
        tx(9002, "FUTURE RESIDENCES", "URA", month(back), "12", "condo", 1_900_000, 800)


def merged_blocks() -> None:
    """One record holding three blocks, the way the real source merges neighbours.

    302 has one house-number point, so it can be placed. 303 has two, so it cannot.
    """
    ident = home("301 SAMPLE DR", 1.3390, 103.8450, "hdb", 1990, 99, "61 years 04 months")
    for name, back_sales in (
        ("301 SAMPLE DR", (0, 4, 8)),
        ("302 SAMPLE DR", (1, 3, 9)),
        ("303 SAMPLE DR", (2, 6)),
    ):
        for back in back_sales:
            hdb_sale(ident, name, "TOA PAYOH", back, "4 ROOM")
            if name != "301 SAMPLE DR":  # these leases end in 2100, not with the record's
                left = 2100 * 12 + 5 - (2026 * 12 + 6 - back)
                transactions[-1]["tenure"] = f"{left // 12} years {left % 12:02d} months"
        for back in (0, 3, 7):
            hdb_rent(ident, name, "TOA PAYOH", back, "4 ROOM")


def misfiled_projects() -> None:
    """Private rows filed under a record with another name."""
    idents = {r["canonical_name"]: r["property_id"] for r in residential}
    for name, filed_under, district, address in (
        ("MAPLE GARDEN", "MAPLE GARDENS", "20", "SAMPLE RISE 1"),  # a spelling variant
        ("KITE HILL", "WREN COURT", "20", "SAMPLE RISE 7"),  # has a record of its own
        ("RIVERWALK SUITES II", "RIVERWALK SUITES", "12", "SAMPLE RISE 2"),  # another project
    ):
        for back in (1, 5, 10):
            tx(
                idents[filed_under],
                name,
                "URA",
                month(back),
                district,
                "condo",
                1_500_000 + back * 10_000,
                800,
                "06 TO 10",
                address=address,
            )
            transactions[-1]["tenure"] = "99 yrs lease commencing from 2020"


def outline(lat: float, lon: float, height: float | None, size_m: float = 30) -> Row:
    half = size_m / 2 / 111_000
    west, east = round(lon - half, 6), round(lon + half, 6)
    south, north = round(lat - half, 6), round(lat + half, 6)
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {
        "type": "Feature",
        "properties": {} if height is None else {"height": height},
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


def house_number(number: str, lat: float, lon: float) -> Row:
    return {
        "type": "Feature",
        "properties": {"addr_housenumber": number},
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
    }


def shaped(feature: Row, **properties: object) -> Row:
    feature["properties"] |= properties
    return feature


def place_name(name: str, lat: float, lon: float) -> Row:
    return {
        "type": "Feature",
        "properties": {"name": name},
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
    }


def named_sites() -> list[Row]:
    """A three-block project with a tower, a site named after another place, and an estate."""
    lat, lon = 1.3316, 103.8572  # RIVERWALK SUITES
    other_lat, other_lon = 1.3492, 103.8579  # THE FERNERY
    block_101 = next(
        (r["lat"], r["lon"]) for r in residential if r["canonical_name"] == "101 SAMPLE LOR 1"
    )
    return [
        shaped(outline(lat, lon, None, 160), kind="site"),
        place_name("Riverwalk Suites Condominium", lat + 0.0002, lon),
        shaped(outline(lat, lon, 120, 14), kind="building_part", min_height=20),
        outline(lat + 0.0005, lon, 88),
        outline(lat, lon + 0.0005, None),
        outline(lat - 0.0005, lon, 4, 6),  # guard house
        shaped(outline(other_lat, other_lon, None, 160), kind="site"),
        place_name("Somewhere Else", other_lat, other_lon),
        outline(other_lat + 0.0005, other_lon, 60),
        shaped(outline(*block_101, None, 60), kind="site"),
        place_name("The Lantern@Sample", *block_101),
    ]


def buildings() -> Row:
    at = {r["canonical_name"]: (r["lat"], r["lon"]) for r in residential}
    features = []
    for n, (name, (lat, lon)) in enumerate(at.items()):
        if name in {"104 SAMPLE LOR 1", "WREN COURT", "THE-OAK"}:
            continue  # no building near the first two; THE-OAK stands in THE OAK's
        if name == "103 SAMPLE LOR 1":
            features.append(outline(lat, lon + 22 / 111_000, 40))  # 7 m from its edge
        elif name in {"102 SAMPLE LOR 1", "SAMPLE GARDEN ESTATE"}:
            features.append(outline(lat, lon, None))  # height unknown
        else:
            features.append(outline(lat, lon, 12 + n % 9 * 8))
    features += [
        outline(1.3392, 103.8462, 45),
        house_number("302", 1.3392, 103.8462),
        outline(1.3401, 103.8452, 45),
        house_number("303", 1.3401, 103.8452),
        outline(1.3380, 103.8443, 45),
        house_number("303", 1.3380, 103.8443),
        *named_sites(),
    ]
    return {"type": "FeatureCollection", "features": features}


def signals() -> Row:
    dims = [
        ("train_station", "MRTs", "Higher means closer to a station."),
        ("hawker_centre", "Hawkers", "Higher means closer to hawker centres."),
        ("preschool", "Preschools", "Higher means closer to preschools."),
        ("childcare", "Childcare", "Higher means closer to childcare centres."),
        ("value_for_money", "Value", "Lower price per lease year scores higher."),
        ("centrality", "Centre", "Higher means closer to the city core."),
    ]
    items = []
    for row in residential:
        scores = {code: round(RNG.uniform(0.05, 1), 3) for code, _, _ in dims}
        scores["childcare"] = scores["preschool"]
        if row["canonical_name"] == "TOWER WITHOUT TENURE":
            del scores["value_for_money"]
        key = "".join(c for c in row["canonical_name"].lower() if c.isalnum())
        items.append({"project_key": key, "signals": scores})
    return {
        "dimensions": [d[0] for d in dims],
        "dimension_metadata": [
            {"code": c, "display_name": n, "tooltip": t, "hidden_by_default": False}
            for c, n, t in dims
        ],
        "items": items,
    }


def amenities() -> Row:
    kinds = [
        "primary_school",
        "secondary_school",
        "junior_college",
        "preschool",
        "childcare",
        "hawker_centre",
        "shopping_mall",
        "supermarket",
        "hospital",
        "police_station",
        "park",
        "sports_facility",
        "bus_stop",
        "bus_stop",
        "primary_school",
    ]
    items = []
    for n, kind in enumerate(kinds):
        items.append(
            {
                "amenity_id": n + 1,
                "facility_type": kind,
                "name": f"SAMPLE {kind.replace('_', ' ').upper()} {n + 1}",
                "lat": round(1.332 + n * 0.0014, 6),
                "lon": round(103.847 + n % 4 * 0.004, 6),
                "status": "operational",
                "source_system": "invented",
                "sports_subtypes": ["swimming_pool", "gym"] if kind == "sports_facility" else [],
            }
        )
    return {"as_of": AS_OF, "items": items}


def transit() -> Row:
    red = {"line_code": "SL", "line_name": "Sample Line", "color_hex": "#d42e12"}
    blue = {"line_code": "TL", "line_name": "Test Line", "color_hex": "#005ec4"}
    stops = [
        ("Sample South", "SL1", 1.3325, 103.8500, [red]),
        ("Sample Central", "SL2", 1.3420, 103.8530, [red, blue]),
        ("Sample North", "SL3", 1.3530, 103.8500, [red]),
        ("Test East", "TL2", 1.3430, 103.8630, [blue]),
    ]

    def line(info: Row, points: list[Row]) -> Row:
        return {
            "line_code": info["line_code"],
            "name": info["line_name"],
            "color_hex": info["color_hex"],
            "status": "operational",
            "segments": [
                {
                    "path": None,
                    "start_lat": a["lat"],
                    "start_lon": a["lon"],
                    "end_lat": b["lat"],
                    "end_lon": b["lon"],
                }
                for a, b in pairwise(points)
            ],
        }

    stations = [
        {
            "name": n,
            "station_code": c,
            "lat": lat,
            "lon": lon,
            "is_interchange": len(on) > 1,
            "status": "operational",
            "lines": on,
        }
        for n, c, lat, lon, on in stops
    ]
    return {
        "as_of": AS_OF,
        "stations": stations,
        "lines": [line(red, stations[:3]), line(blue, [stations[1], stations[3]])],
    }


ROADS = {
    "lines": [
        {
            "id": 1,
            "name": "SAMPLE EXPRESSWAY",
            "road_class": "expressway",
            "road_code": "SAMPLE EXPRESSWAY",
            "color_hex": "#e11d48",
        },
        {
            "id": 2,
            "name": "SAMPLE ROAD",
            "road_class": "major_road",
            "road_code": "SAMPLE ROAD",
            "color_hex": "#6b7280",
        },
    ],
    "segments": [
        {"road_line_id": 1, "path": [[103.845, 1.330], [103.845, 1.356]]},
        {"road_line_id": 1, "path": [[103.845, 1.356], [103.850, 1.360]]},
        {"road_line_id": 2, "path": [[103.846, 1.340], [103.864, 1.341]]},
    ],
}


def write(relative: str, payload: Row) -> None:
    """One record per line, so changes can be reviewed."""
    parts = []
    for key, value in payload.items():
        if isinstance(value, list) and value:
            lines = ",\n".join(json.dumps(v, ensure_ascii=False) for v in value)
            parts.append(f'"{key}": [\n{lines}\n]')
        else:
            parts.append(f'"{key}": {json.dumps(value, ensure_ascii=False)}')
    path = ROOT / relative
    path.parent.mkdir(exist_ok=True)
    path.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8")


def main() -> None:
    hdb_blocks()
    private_homes()
    unlinked()
    merged_blocks()
    misfiled_projects()
    write("transactions-browsable.json", {"items": transactions})
    write("geodata/residential-listings.json", {"items": residential})
    write("accessibility-signals.json", signals())
    write("geodata/amenities.json", amenities())
    write("geodata/transit-overlay.json", transit())
    write("geodata/road-overlay.json", ROADS)
    write("buildings.geojson", buildings())


if __name__ == "__main__":
    main()
