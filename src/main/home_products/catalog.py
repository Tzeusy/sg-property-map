"""The open catalog: every dataset behind the map, with field definitions and raw rows."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterator
from itertools import groupby
from typing import Any

from main.home_products import rules
from main.home_products.naming import display_name
from main.home_products.products import Built, expected_by, market_of, to_tx
from main.home_products.source import Row, Source

PAGE_ROWS = 20_000
GROUPS = [
    ("transport", "Public Transport and Roads"),
    ("amenities", "Amenities"),
    ("education", "Education"),
    ("health", "Health and Safety"),
    ("recreation", "Recreation"),
    ("residential", "Residential"),
    ("market", "Market Data"),
    ("map", "Map Background"),
]
_GOV = "https://data.gov.sg/datasets/"
_MAPS = [
    ("OpenStreetMap", "https://www.openstreetmap.org/copyright"),
    ("Protomaps", "https://protomaps.com"),
]
_LTA = ("LTA DataMall", "https://datamall.lta.gov.sg/content/datamall/en.html")
_URA = ("URA REALIS", "https://eservice.ura.gov.sg/reis")
_MOE = ("data.gov.sg (MOE)", f"{_GOV}d_688b934f82c1059ed0a6993d2a829089/view")
_NEA = ("data.gov.sg (NEA)", f"{_GOV}d_4a086da0a5553be1d89383cd90d07ecd/view")
_ECDA = ("data.gov.sg (ECDA)", f"{_GOV}d_61eefab99958fd70e6aab17320a71f1c/view")
_SPF = ("data.gov.sg (SPF)", f"{_GOV}d_83525629a0051cffb0d3979b1cbfea96/view")
_HDB = ("data.gov.sg (HDB)", "https://data.gov.sg/collections/189/view")
_OSM = ("OpenStreetMap", "https://www.openstreetmap.org/copyright")
_WIKI = "https://en.wikipedia.org/wiki/"
_OSM_AMENITY_IDS = frozenset({"parks", "supermarkets"})
CLASS_NAMES = ["HDB", "Condominium or apartment", "Landed", "Mixed landed and non-landed"]
LOCATION_NAMES = ["verified", "approximate", "failed"]

# id, label, group, description, facility type, source
AMENITIES = [
    ("bus_stops", "Bus Stops", "transport", "Public bus stops", "bus_stop", _LTA),
    (
        "hawker_centres",
        "Hawker Centres",
        "amenities",
        "Hawker centres and cooked food stalls",
        "hawker_centre",
        ("data.gov.sg (NEA)", f"{_GOV}d_4a086da0a5553be1d89383cd90d07ecd/view"),
    ),
    (
        "shopping_malls",
        "Shopping Malls",
        "amenities",
        "Shopping malls",
        "shopping_mall",
        ("Wikipedia", f"{_WIKI}List_of_shopping_malls_in_Singapore"),
    ),
    (
        "supermarkets",
        "Supermarkets",
        "amenities",
        "Supermarkets and grocery stores",
        "supermarket",
        ("OpenStreetMap", "https://www.openstreetmap.org/copyright"),
    ),
    (
        "primary_schools",
        "Primary Schools",
        "education",
        "MOE primary schools",
        "primary_school",
        _MOE,
    ),
    (
        "secondary_schools",
        "Secondary Schools",
        "education",
        "MOE secondary schools",
        "secondary_school",
        _MOE,
    ),
    ("junior_colleges", "Junior Colleges", "education", "Junior colleges", "junior_college", _MOE),
    (
        "preschools",
        "Preschools",
        "education",
        "Registered preschools",
        "preschool",
        ("data.gov.sg (ECDA)", f"{_GOV}d_61eefab99958fd70e6aab17320a71f1c/view"),
    ),
    (
        "childcare",
        "Childcare Centres",
        "education",
        "Licensed childcare centres",
        "childcare",
        ("data.gov.sg (ECDA)", f"{_GOV}d_5d668e3f544335f8028f546827b773b4/view"),
    ),
    (
        "hospitals",
        "Hospitals",
        "health",
        "Public and private hospitals",
        "hospital",
        ("Wikipedia", f"{_WIKI}List_of_hospitals_in_Singapore"),
    ),
    (
        "police_stations",
        "Police Stations",
        "health",
        "Neighbourhood police centres",
        "police_station",
        ("data.gov.sg (SPF)", f"{_GOV}d_83525629a0051cffb0d3979b1cbfea96/view"),
    ),
    (
        "parks",
        "Parks",
        "recreation",
        "Parks and nature reserves",
        "park",
        ("OpenStreetMap", "https://www.openstreetmap.org/copyright"),
    ),
    (
        "sports_facilities",
        "Sports Facilities",
        "recreation",
        "Sports facilities and venues",
        "sports_facility",
        ("data.gov.sg", f"{_GOV}d_2cfb0867cdeb2b7303068995699dc33b/view"),
    ),
]
MARKET = [
    (
        "ura_sales",
        "URA Sales (Private)",
        "Private residential sale transactions",
        "sale_private",
        _URA,
    ),
    (
        "ura_rentals",
        "URA Rentals (Private)",
        "Private residential rental transactions",
        "rent_private",
        _URA,
    ),
    (
        "hdb_resale",
        "HDB Resale",
        "Public housing resale transactions",
        "sale_hdb",
        ("data.gov.sg (HDB)", f"{_GOV}d_8b84c4ee58e3cfc0ece0d773c8ca6abc/view"),
    ),
    (
        "hdb_rentals",
        "HDB Rentals",
        "Public housing rental transactions",
        "rent_hdb",
        ("data.gov.sg (HDB)", f"{_GOV}d_c9f57187485a850908655db0e8cfe651/view"),
    ),
]


def _f(
    key: str, label: str, kind: str, definition: str, unit: str | None = None, derived: bool = False
) -> Row:
    return {
        "key": key,
        "label": label,
        "type": kind,
        "unit": unit,
        "def": definition,
        "derived": derived,
    }


NAME = _f("name", "Name", "text", "Name as the source gives it.")
STATUS = _f("status", "Status", "text", "Whether it is operating, under construction or planned.")
LAT = _f("lat", "Latitude", "number", "Position north of the equator (WGS84).", "degrees")
LON = _f("lon", "Longitude", "number", "Position east of Greenwich (WGS84).", "degrees")
ORIGIN = _f("source", "Source", "text", "The system the record was collected from.")
COLOUR = _f("color", "Colour", "text", "Colour used to draw it on the map.")
SEGMENTS = _f("segments", "Segments", "number", "Number of drawn pieces.", derived=True)

INDEX_FIELDS = [
    _f("home", "Home ID", "text", "Readable identifier made from the home's name.", derived=True),
    NAME,
    _f(
        "class",
        "Class",
        "text",
        "From the home's transactions: landed when at least 80% are of "
        "landed types, mixed between 20% and 80%.",
        derived=True,
    ),
    _f(
        "area",
        "District or town",
        "text",
        "Postal district of its private transactions, or HDB town.",
    ),
    _f(
        "lease_end",
        "Lease ends",
        "number",
        "Lease start plus length. 0 means freehold and 9999 means 900 years or more.",
        "year",
        True,
    ),
    _f(
        "psf",
        "Sale price per sq ft",
        "money",
        "Median over the period stated beside it.",
        "SGD per sq ft",
        True,
    ),
    _f("price", "Sale price", "money", "Median over the period stated beside it.", "SGD", True),
    _f("sale_n", "Sales counted", "number", "Sales behind the sale figures.", derived=True),
    _f(
        "sale_w",
        "Sale period",
        "number",
        "12 months to the latest published month, or 36 when "
        "12 months hold fewer than three sales.",
        "months",
        True,
    ),
    _f("rent", "Monthly rent", "money", "Median over the period stated beside it.", "SGD", True),
    _f(
        "rent_psf",
        "Rent per sq ft",
        "money",
        "Private homes only. Estimated, because URA gives "
        "rental floor areas as ranges; open-ended ranges are left out.",
        "SGD per sq ft",
        True,
    ),
    _f("rent_n", "Rentals counted", "number", "Rentals behind the rent figures.", derived=True),
    _f(
        "rent_w",
        "Rental period",
        "number",
        "12 or 36 months, by the same rule as sales.",
        "months",
        True,
    ),
    _f(
        "chg",
        "12-month change",
        "number",
        "Median sale price per sq ft in the latest 12 months "
        "against the 12 before. Needs three sales in each. 0.05 means 5%.",
        "ratio",
        True,
    ),
    _f(
        "yld",
        "Gross yield",
        "number",
        "Yearly median rent over median sale price, before any "
        "costs. Private: per sq ft, with similar sizes sold and rented. HDB: within one flat "
        "type.",
        "ratio",
        True,
    ),
    _f(
        "station_m",
        "Distance to station",
        "number",
        "Straight line to the nearest MRT or LRT station, to the nearest 10 m.",
        "metres",
        True,
    ),
    _f(
        "pri1",
        "Primary schools within 1 km",
        "number",
        "Straight-line estimate; confirm with official sources.",
        derived=True,
    ),
    _f(
        "pri2",
        "Primary schools 1 to 2 km",
        "number",
        "Straight-line estimate; confirm with official sources.",
        derived=True,
    ),
    _f(
        "location",
        "Location check",
        "text",
        "Verified against other homes in its district or "
        "town. Approximate homes share a point or cannot be checked.",
        derived=True,
    ),
    LAT,
    LON,
]


def _table(rows: list[list[Any]], fields: list[Row]) -> list[Row]:
    return [{"columns": [f["key"] for f in fields], "rows": rows}]


def _entry(
    ident: str,
    label: str,
    group: str,
    description: str,
    source: Any,
    fields: list[Row],
    rows: list[list[Any]],
    *,
    date: str | None = None,
    note: str | None = None,
    kind: str = "table",
) -> tuple[Row, list[Row]]:
    pages = (
        [
            {"columns": [f["key"] for f in fields], "rows": rows[i : i + PAGE_ROWS]}
            for i in range(0, max(len(rows), 1), PAGE_ROWS)
        ]
        if kind == "transactions"
        else _table(rows, fields)
    )
    sources = source if isinstance(source, list) else [source]
    return {
        "id": ident,
        "label": label,
        "group": group,
        "description": description,
        "sources": [{"label": a, "url": b} for a, b in sources],
        "date": date,
        "row_count": len(rows),
        "note": note,
        "fields": fields,
        "kind": kind,
    }, pages


def _transport(source: Source, note: str) -> Iterator[tuple[Row, list[Row]]]:
    transit = source.transit
    fields = [
        _f("code", "Code", "text", "Official station code."),
        NAME,
        _f("lines", "Lines", "text", "Lines that serve it."),
        _f("interchange", "Interchange", "text", "Whether passengers can change lines here."),
        STATUS,
        LAT,
        LON,
    ]
    yield _entry(
        "train_stations",
        "Train Stations",
        "transport",
        "MRT and LRT stations",
        _LTA,
        fields,
        [
            [
                s["station_code"],
                s["name"],
                ", ".join(x["line_name"] for x in s["lines"]),
                "Yes" if s["is_interchange"] else "No",
                s["status"],
                s["lat"],
                s["lon"],
            ]
            for s in transit["stations"]
        ],
        note=note,
    )
    on_line: defaultdict[str, list[Row]] = defaultdict(list)
    for s in transit["stations"]:
        for line in s["lines"]:
            on_line[line["line_code"]].append(s)
    fields = [
        _f("code", "Code", "text", "Line code."),
        NAME,
        COLOUR,
        STATUS,
        SEGMENTS,
        _f("stations", "Stations", "text", "Stations on the line.", derived=True),
    ]
    yield _entry(
        "train_lines",
        "Train Lines",
        "transport",
        "MRT and LRT rail lines",
        _LTA,
        fields,
        [
            [
                x["line_code"],
                x["name"],
                x["color_hex"],
                x["status"],
                len(x["segments"]),
                ", ".join(s["name"] for s in on_line[x["line_code"]]),
            ]
            for x in transit["lines"]
        ],
        note=note,
    )
    pieces: defaultdict[Any, int] = defaultdict(int)
    for segment in source.roads["segments"]:
        pieces[segment["road_line_id"]] += 1
    fields = [
        NAME,
        _f("class", "Class", "text", "Expressway or major road."),
        COLOUR,
        SEGMENTS,
    ]
    yield _entry(
        "roads",
        "Expressways and Major Roads",
        "transport",
        "Singapore expressways and major roads",
        ("data.gov.sg", f"{_GOV}d_10480c0b59e65663dfae1028ff4aa8bb/view"),
        fields,
        [
            [
                x["name"],
                "Expressway" if x["road_class"] == "expressway" else "Major road",
                x["color_hex"],
                pieces[x["id"]],
            ]
            for x in source.roads["lines"]
        ],
        note=note,
    )


def _basemap_date(basemap: Row | None) -> str | None:
    build = str((basemap or {}).get("source_build") or "")
    if len(build) == 8 and build.isdigit():
        return f"{build[:4]}-{build[4:6]}-{build[6:]}"
    return None


def _amenities(
    source: Source, note: str, basemap_date: str | None = None
) -> Iterator[tuple[Row, list[Row]]]:
    by_type: defaultdict[str, list[Row]] = defaultdict(list)
    for a in source.amenities:
        by_type[a["facility_type"]].append(a)
    for ident, label, group, description, facility, link in AMENITIES:
        fields, extra = [NAME, STATUS, LAT, LON, ORIGIN], facility == "sports_facility"
        if extra:
            fields = [
                NAME,
                _f("subtypes", "Facilities", "text", "Kinds of facility on site."),
                STATUS,
                LAT,
                LON,
                ORIGIN,
            ]
        rows = [
            [
                a["name"],
                *([", ".join(a.get("sports_subtypes") or []).replace("_", " ")] if extra else []),
                a["status"],
                a["lat"],
                a["lon"],
                a["source_system"],
            ]
            for a in sorted(by_type[facility], key=lambda a: (a["name"], a["lat"], a["lon"]))
        ]
        if ident in _OSM_AMENITY_IDS and basemap_date is not None:
            entry_date: str | None = basemap_date
            entry_note = (
                f"Extracted from the Protomaps OpenStreetMap basemap build of {basemap_date}."
            )
        else:
            entry_date = None
            entry_note = note
        yield _entry(
            ident, label, group, description, link, fields, rows, date=entry_date, note=entry_note
        )


def _homes(built: Built, as_of: str) -> Iterator[tuple[Row, list[Row]]]:
    index = built.products["home_index"]["homes"]
    keys = [f["key"] for f in INDEX_FIELDS]

    def value(key: str, i: int) -> Any:
        if key == "home":
            return built.homes[i].id
        if key == "class":
            return CLASS_NAMES[index["cls"][i]]
        if key == "location":
            return LOCATION_NAMES[index["loc"][i]]
        return index[key][i]

    yield _entry(
        "homes",
        "Home Figures",
        "residential",
        "Every home on the map, with the calculated figures it is coloured by",
        [_URA, _HDB],
        INDEX_FIELDS,
        [[value(k, i) for k in keys] for i in range(len(built.homes))],
        date=as_of,
        note="Calculated from the four transaction datasets in Market Data. A home is the "
        "block or project its transactions name. Homes the source had merged are listed "
        "separately, and are marked approximate when their own location could not be confirmed.",
    )
    simple = [
        INDEX_FIELDS[0],
        NAME,
        INDEX_FIELDS[3],
        _f("tenure", "Lease ends", "number", INDEX_FIELDS[4]["def"], "year", True),
        LAT,
        LON,
    ]
    for ident, label, description, classes in (
        ("residential_hdb", "HDB Buildings", "HDB residential properties", {0}),
        ("residential_private", "Private Properties", "Private residential properties", {1, 2, 3}),
    ):
        yield _entry(
            ident,
            label,
            "residential",
            description,
            [_URA, _HDB],
            simple,
            [
                [
                    built.homes[i].id,
                    index["name"][i],
                    index["area"][i],
                    index["lease_end"][i],
                    index["lat"][i],
                    index["lon"][i],
                ]
                for i, h in enumerate(built.homes)
                if h.cls in classes
            ],
            date=as_of,
        )
    signals = built.products["home_signals"]
    fields = [INDEX_FIELDS[0], NAME] + [
        _f(d["code"], d["name"], "number", d["tip"], "0 to 100", True) for d in signals["dims"]
    ]
    yield _entry(
        "home_signals",
        "Place Scores",
        "residential",
        "How each home scores on access to places and value for money",
        [_LTA, _URA, _HDB, _MOE, _NEA, _ECDA, _SPF, _OSM],
        fields,
        [
            [built.homes[i].id, index["name"][i], *(s[i] for s in signals["scores"])]
            for i in range(len(built.homes))
        ],
        date=as_of,
        note="Childcare is left out because its scores repeat Preschools. Homes whose location "
        "failed its check have only a value score (unless split from a merged record). Homes "
        "split from a merged record share its location scores when they stand within 300 m of "
        "it, never inherit its value score, and otherwise have none.",
    )


def _market(source: Source, built: Built) -> Iterator[tuple[Row, list[Row]]]:
    by_market: defaultdict[str, list[Row]] = defaultdict(list)
    for row in source.transactions:
        by_market[market_of(row)].append(row)
    ids = [h.id for h in built.homes]
    has_types = "home_flat_types" in built.products
    for ident, label, description, market, link in MARKET:
        sale, hdb = market.startswith("sale"), market.endswith("hdb")
        amount = _f(
            "amount",
            "Price" if sale else "Monthly rent",
            "money",
            "Price paid." if sale else "Rent agreed for the month.",
            "SGD",
        )
        area = _f(
            "size",
            "Floor area",
            "number",
            "Floor area."
            if sale
            else "Middle of the range the source gives. For an open-ended range, the known bound.",
            "sq ft",
            not sale,
        )
        psf = _f(
            "psf",
            "Per sq ft",
            "money",
            "Amount divided by floor area."
            + ("" if sale else " An estimate; empty for open-ended ranges."),
            "SGD per sq ft",
            True,
        )
        columns: list[tuple[Row, Callable[[Row, Any], Any]]] = [
            (
                _f("date", "Month", "date", "Month the contract was signed or registered."),
                lambda r, t: r["contract_date"][:7],
            ),
            (
                _f(
                    "home",
                    "Home ID",
                    "text",
                    "The home on the map, empty when the record could not be linked to one.",
                    derived=True,
                ),
                lambda r, t: (
                    ids[i] if (i := built.home_of_tx.get(r["transaction_id"])) is not None else None
                ),
            ),
            (
                _f("name", "Block" if hdb else "Project", "text", "As the source gives it."),
                lambda r, t: display_name(r["project"]),
            ),
            (
                _f(
                    "area",
                    "Town" if hdb else "District",
                    "text",
                    "HDB town." if hdb else "Postal district.",
                ),
                lambda r, t: r["district"].title() if r["district"] else None,
            ),
            (amount, lambda r, t: t.amount),
        ]
        if sale or not hdb:
            columns += [
                (area, lambda r, t: t.area),
                (psf, lambda r, t: rules.half_up(t.psf, 0 if not t.is_rent else 2)),
            ]
        if sale:
            columns.append(
                (
                    _f("floor", "Floor", "text", "Range of floors, not the exact floor."),
                    lambda r, t: t.floor or None,
                )
            )
        columns.append(
            (
                _f("type", "Flat type" if hdb else "Unit type", "text", "As the source gives it."),
                lambda r, t: t.unit_type or None,
            )
        )
        rows = sorted(
            by_market[market],
            key=lambda r: (r["contract_date"], r["project"], r["transaction_id"]),
            reverse=True,
        )
        end = built.end_month[market]
        note = "HDB rentals carry no floor area." if market == "rent_hdb" else None
        if hdb and not has_types:
            missing = (
                "This revision does not include flat type, so block figures mix flat "
                "types and HDB yield is not given."
            )
            note = f"{note} {missing}" if note else missing
        entry, pages = _entry(
            ident,
            label,
            "market",
            description,
            link,
            [c for c, _ in columns],
            [[read(r, t) for _, read in columns] for r in rows for t in (to_tx(r),)],
            date=f"{end // 12}-{end % 12 + 1:02d}" if end is not None else None,
            note=note,
            kind="transactions",
        )
        entry["expected_by"] = expected_by(end)
        yield entry, pages


def _by_home(shapes: list[Row]) -> Iterator[tuple[int, list[Row]]]:
    for i, group in groupby(shapes, key=lambda p: p["i"]):
        yield i, list(group)


def _map(built: Built, basemap: Row | None) -> Iterator[tuple[Row, list[Row]]]:
    build = str((basemap or {}).get("source_build") or "")
    date = _basemap_date(basemap)
    if outlines := built.products.get("home_footprints"):
        yield _entry(
            "building_outlines",
            "Building Outlines",
            "map",
            "The buildings matched to each home, drawn when zoomed in",
            _MAPS,
            [
                INDEX_FIELDS[0],
                NAME,
                _f("height", "Height", "number", "Height of the tallest building drawn.", "m"),
                _f(
                    "height_from",
                    "Height from",
                    "text",
                    "Source, or assumed when the source gives no height for some of them.",
                    derived=True,
                ),
                _f(
                    "match",
                    "Match",
                    "text",
                    "Whether the home's point is inside a building, within 15 m of one, or only "
                    "on the same named site.",
                    derived=True,
                ),
                _f(
                    "shapes",
                    "Shapes",
                    "number",
                    "Buildings and tower parts drawn for the home.",
                    derived=True,
                ),
            ],
            [
                [
                    built.homes[i].id,
                    built.homes[i].name,
                    max(p["h"] for p in shapes),
                    "assumed" if any(p.get("ha") for p in shapes) else "source",
                    ("inside", "nearby", "same site")[min(p["q"] for p in shapes)],
                    len(shapes),
                ]
                for i, shapes in _by_home(outlines["shapes"])
            ],
            date=date,
            note="A building shared by several homes is matched to the closest one. A project "
            "takes every block on a site named after it. Homes without a match are points.",
        )
    if basemap:
        yield _entry(
            "background_map",
            "Background Map",
            "map",
            "Land, water, roads, parks and place names behind the homes",
            _MAPS,
            [
                _f("item", "Item", "text", "What the row describes."),
                _f("value", "Value", "text", "As recorded when the map was built."),
            ],
            [
                ["Protomaps build", build or "not recorded"],
                ["Area (west, south, east, north)", ", ".join(map(str, basemap["bbox"]))],
                ["File size in bytes", str(basemap["bytes"])],
            ],
            date=date,
            note="Used for orientation only. No price or score is calculated from it, except "
            "that its house numbers help place some HDB blocks.",
        )


def build_catalog(
    source: Source, built: Built, as_of: str, basemap: Row | None = None
) -> list[tuple[Row, list[Row]]]:
    note = (
        f"Included in the export of {as_of}. The source's own date is not recorded, so its "
        "age is unknown."
    )
    entries = [
        *_transport(source, note),
        *_amenities(source, note, _basemap_date(basemap)),
        *_homes(built, as_of),
        *_market(source, built),
        *_map(built, basemap),
    ]
    order = [g for g, _ in GROUPS]
    return sorted(entries, key=lambda e: order.index(e[0]["group"]))
