"""Rules and publication of the property map's per-home data products.

Spec: REQ-property-map-data-products-001 to 005, 007, 009 and 010. No database is used.
"""

from __future__ import annotations

import gzip
import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from main.home_products import footprints, products, publish, rules
from main.home_products.__main__ import run
from main.home_products.blocks import split_blocks, split_projects, street_check
from main.home_products.buildings import Buildings, load_geojson, place
from main.home_products.footprints import choose_matches, pack
from main.home_products.naming import (
    differs_by_plural,
    display_name,
    expand_ids,
    id_exceptions,
    project_key,
    slug,
    unique_ids,
)
from main.home_products.rules import Figure, Tx
from main.home_products.source import load_source
from main.services.hdb_towns import HDB_TOWN_CENTROIDS

CITY = Path(__file__).parents[2] / "web" / "fixtures" / "city"
CITY_ARGS = ["--source", str(CITY), "--buildings", str(CITY / "buildings.geojson")]
END = 2026 * 12 + 6


def sale(back: int, psf: int = 1000, area: int = 1000, kind: str = "") -> Tx:
    return Tx(END - back, False, psf * area, area, rules.AREA_EXACT, "", kind)


def rent(back: int, amount: int = 3000, area: int | None = 1000, kind: str = "") -> Tx:
    return Tx(END - back, True, amount, area, rules.AREA_BAND, "", kind)


def read(path: Path) -> Any:
    return json.loads(gzip.decompress(path.read_bytes()))


@pytest.fixture(scope="module")
def city(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("city")
    assert run([*CITY_ARGS, "--out", str(out)]) == 0
    return out


@pytest.fixture(scope="module")
def manifest(city: Path) -> dict[str, Any]:
    return json.loads((city / "manifest.json").read_text())


@pytest.fixture(scope="module")
def index(city: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    return read(city / manifest["products"]["home_index"]["path"])


def home_ids(index: dict[str, Any]) -> list[str]:
    return expand_ids(index["homes"]["name"], index["homes"]["id"])


def record(index: dict[str, Any], ident: str) -> dict[str, Any]:
    i = home_ids(index).index(ident)
    return {k: v[i] for k, v in index["homes"].items() if k != "id"}


# Spec: REQ-property-map-data-products-003


def test_three_sales_in_twelve_months_use_the_short_window() -> None:
    result = rules.figure([sale(0, 900), sale(5, 1000), sale(11, 1200), sale(12, 9000)], END)
    assert (result.psf, result.count, result.window) == (1000, 3, 12)


def test_two_recent_sales_widen_to_thirty_six_months() -> None:
    result = rules.figure([sale(0, 900), sale(11, 1000), sale(35, 1400), sale(36, 9000)], END)
    assert (result.psf, result.count, result.window) == (1000, 3, 36)


def test_window_is_36_even_when_it_adds_nothing() -> None:
    assert rules.figure([sale(1)], END).window == 36


def test_old_sales_give_no_figure() -> None:
    assert rules.figure([sale(36)], END) == Figure()


def test_change_needs_three_sales_in_each_year() -> None:
    after = [sale(b, 1100) for b in (0, 5, 11)]
    before = [sale(b, 1000) for b in (12, 17, 23)]
    full = rules.change(after + before, END)
    assert full.value == pytest.approx(0.1)
    assert (full.before, full.after, full.mix_changed) == (3, 3, False)
    thin = rules.change(after + before[:2], END)
    assert (thin.value, thin.before, thin.after) == (None, 2, 3)


@pytest.mark.parametrize(("area", "marked"), [(1150, False), (1160, True), (840, True)])
def test_change_is_marked_when_sizes_move(area: int, marked: bool) -> None:
    txs = [sale(b, area=area) for b in (0, 1, 2)] + [sale(b) for b in (12, 13, 14)]
    assert rules.change(txs, END).mix_changed is marked


def test_private_yield_needs_similar_sizes_and_three_of_each() -> None:
    sales = rules.figure([sale(b) for b in (0, 1, 2)], END)
    assert rules.private_yield(
        sales, rules.figure([rent(b) for b in (0, 1, 2)], END)
    ) == pytest.approx(0.036)
    at_limit = rules.figure([rent(b, area=1250) for b in (0, 1, 2)], END)
    assert rules.private_yield(sales, at_limit) is not None
    too_big = rules.figure([rent(b, area=1260) for b in (0, 1, 2)], END)
    assert rules.private_yield(sales, too_big) is None
    assert rules.private_yield(sales, rules.figure([rent(b) for b in (0, 1)], END)) is None


def test_rent_per_square_foot_rests_on_enough_known_sizes() -> None:
    open_band = [Tx(END - b, True, 3000, 3229, rules.AREA_OPEN_BAND, "", "") for b in range(4)]
    thin = rules.figure([rent(0), *open_band], END)
    assert (thin.amount, thin.count, thin.psf) == (3000, 5, None)
    assert rules.figure([rent(0), rent(1), rent(2), *open_band], END).psf == 3
    assert rules.figure([rent(0)], END).psf == 3  # one rental, and the reader is told so


def test_hdb_yield_never_combines_flat_types() -> None:
    end: dict[str, int | None] = dict.fromkeys(products.MARKETS, END)
    sales = [sale(b, 500, kind="3 ROOM") for b in (0, 1, 2)]
    other = [rent(b, area=None, kind="4 ROOM") for b in (0, 1, 2)]
    assert products.figures(rules.CLASS_HDB, sales, other, end)["yld"] is None
    same = [rent(b, 2500, None, "3 ROOM") for b in (0, 1, 2)]
    assert products.figures(rules.CLASS_HDB, sales, same + other, end)["yld"] == 0.06


def test_rental_bands() -> None:
    assert rules.rental_area_kind(95 * 10.7639) == rules.AREA_BAND
    assert rules.rental_area_kind(300 * 10.7639) == rules.AREA_OPEN_BAND
    assert Tx(END, True, 9000, 3229, rules.AREA_OPEN_BAND, "", "").psf is None


def test_lease_comes_from_start_and_term_only() -> None:
    assert rules.lease_end(["62 years 01 month"], 1987, 99) == 2086
    assert rules.lease_end(["62 years 01 month"], None, None) is None
    assert rules.lease_end(["Freehold"], None, None) == 0
    assert rules.lease_end(["999 yrs lease commencing from 1885"], None, None) == 9999
    assert rules.lease_end([None, "99 yrs lease commencing from 2011"], None, None) == 2110


def test_hdb_homes_have_no_rent_per_square_foot(index: dict[str, Any]) -> None:
    homes = index["homes"]
    assert all(r is None for r, c in zip(homes["rent_psf"], homes["cls"], strict=True) if c == 0)
    assert any(r is not None for r in homes["rent"])


# Spec: REQ-property-map-data-products-010


@pytest.mark.parametrize(
    ("landed", "other", "expected"),
    [(8, 2, 2), (79, 21, 3), (3, 7, 3), (2, 8, 1), (0, 5, 1)],
)
def test_class_follows_transactions(landed: int, other: int, expected: int) -> None:
    types = Counter({"terrace house": landed, "non-landed properties 2 bedroom": other})
    assert rules.home_class("private", Counter({"URA": landed + other}), types) == expected


def test_class_falls_back_to_the_label_then_excludes(manifest: dict[str, Any]) -> None:
    assert rules.home_class("landed", Counter(), Counter()) == rules.CLASS_LANDED
    assert rules.home_class(None, Counter(), Counter()) is None
    assert manifest["counts"]["excluded_unclassed"] == 1


# Spec: REQ-property-map-data-products-009


def test_location_statuses() -> None:
    cluster = [(1.30 + n * 0.001, 103.8) for n in range(7)]
    points = [*cluster, (1.40, 103.8), (1.31, 103.8), (1.40, 103.8), (1.30, 103.9)]
    groups = ["A"] * 10 + ["B"]
    unsure = [False] * 8 + [True, True, False]
    assert rules.location_statuses(points, groups, unsure) == [0] * 7 + [2, 1, 2, 1]


def test_fallback_points_do_not_vouch_for_each_other() -> None:
    right = [(1.30, 103.8)] * 6
    wrong = [(1.40, 103.8)] * 7
    statuses = rules.location_statuses(right + wrong, ["A"] * 13, [False] * 7 + [True] * 6)
    assert statuses == [0] * 6 + [2] * 7


def test_private_projects_on_one_point_are_not_verified() -> None:
    def home(name: str, area: str, lat: float) -> products.Home:
        return products.Home(
            {}, name, rules.CLASS_CONDO, area, "", None, [], [], [], lat, 103.8, (lat, 103.8)
        )

    near = [home(f"Near {n}", "D01", 1.300 + n / 1000) for n in range(1, 8)]
    far = [home(f"Far {n}", "D09", 1.320 + n / 1000) for n in range(1, 8)]
    own, other = home("Marina Court", "D01", 1.3), home("Martin Court", "D09", 1.3)
    products._locate([*near, *far, own, other], None)
    assert {h.loc for h in near + far} == {rules.LOCATION_OK}
    assert (own.loc, other.loc) == (rules.LOCATION_APPROX, rules.LOCATION_FAILED)


def test_failed_location_has_no_place_facts(
    city: Path, index: dict[str, Any], manifest: dict[str, Any]
) -> None:
    home = record(index, "misplaced-residences")
    assert home["loc"] == 2
    assert [home[k] for k in ("station", "station_m", "pri1", "pri2")] == [None] * 4
    assert home["psf"] is not None
    i = home_ids(index).index("misplaced-residences")
    signals = read(city / manifest["products"]["home_signals"]["path"])
    by_code = dict(zip((d["code"] for d in signals["dims"]), signals["scores"], strict=True))
    assert by_code.pop("value_for_money")[i] is not None
    assert {scores[i] for scores in by_code.values()} == {None}
    counts = manifest["counts"]
    # 201 SAMPLE ST 22 happens to stand on Bishan's centre, so it counts as approximate.
    assert (counts["location_approx"], counts["location_failed"]) == (5, 3)


def test_a_block_at_its_town_centre_is_never_verified() -> None:
    source = load_source(CITY)
    row = next(r for r in source.residential if r["canonical_name"] == "101 SAMPLE LOR 1")
    centre = HDB_TOWN_CENTROIDS["TOA PAYOH"]
    row["lat"], row["lon"] = centre
    for tx in source.transactions:
        if tx["property_id"] == row["property_id"]:
            tx["lat"], tx["lon"] = centre
    homes = products.build(source, None).homes
    assert next(h.loc for h in homes if h.name.upper() == "101 SAMPLE LOR 1") != 0


# Spec: REQ-property-map-data-products-005


def test_one_home_per_building_within_fifteen_metres() -> None:
    matches = choose_matches([(0, 7, 4.0), (1, 7, 0.0), (2, 8, 15.0), (3, 9, 15.1)])
    assert matches == {1: True, 2: False}


def test_city_footprints(city: Path, manifest: dict[str, Any], index: dict[str, Any]) -> None:
    collection = read(city / manifest["products"]["home_footprints"]["path"])
    ids = home_ids(index)
    found = {ids[p["i"]]: p for p in reversed(collection["shapes"])}
    counts = manifest["counts"]
    assert len(found) == counts["footprints_inside"] + counts["footprints_near"]
    assert len(ids) - len(found) == counts["footprints_none"]
    assert (found["101-sample-lor-1"]["q"], found["103-sample-lor-1"]["q"]) == (0, 1)
    assert (found["102-sample-lor-1"]["h"], found["102-sample-lor-1"]["ha"]) == (36, 1)
    assert found["sample-garden-estate"]["h"] == 9
    assert "ha" not in found["101-sample-lor-1"]
    absent = {"104-sample-lor-1", "wren-court", "204-sample-st-22", "misplaced-residences"}
    assert not absent & set(found)
    assert len({"the-oak", "the-oak-2"} & set(found)) == 1


def test_a_project_takes_the_blocks_and_towers_of_its_named_site(
    city: Path, manifest: dict[str, Any], index: dict[str, Any]
) -> None:
    collection = read(city / manifest["products"]["home_footprints"]["path"])
    ids = home_ids(index)
    drawn: dict[str, list[dict[str, Any]]] = {}
    for p in collection["shapes"]:
        drawn.setdefault(ids[p["i"]], []).append(p)
    shapes = drawn["riverwalk-suites"]
    # Its own block, two more on the site and a tower; the guard house is left out.
    assert sorted((p["q"], p.get("f", 0), p.get("ha", 0)) for p in shapes) == [
        (0, 0, 0),
        (0, 20, 0),
        (2, 0, 0),
        (2, 0, 1),
    ]
    assert {120, 88} < {p["h"] for p in shapes}
    # Its site carries another place's name, so the second block there stays neutral.
    assert len(drawn["the-fernery"]) == 1
    assert manifest["counts"]["footprints_more_blocks"] == 2
    assert len({p["b"] for p in collection["shapes"]}) == len(collection["shapes"])


def test_hdb_blocks_carry_the_name_of_their_estate(
    manifest: dict[str, Any], index: dict[str, Any]
) -> None:
    homes = index["homes"]
    alt = dict(zip(homes["name"], homes["alt"], strict=True))
    assert alt["101 Sample Lor 1"] == "The Lantern@Sample"
    assert alt["104 Sample Lor 1"] == ""
    assert manifest["counts"]["estates_named"] == sum(
        a == "The Lantern@Sample" for a in alt.values()
    )


def test_a_site_with_two_names_gives_none() -> None:
    buildings = Buildings()
    buildings.add_site(place(1.3, 103.85).buffer(50))
    row: dict[str, Any] = {"row": {}, "area": "", "alt": "", "lease_end": None}
    row |= {"sales": [], "rents": [], "tx_ids": [], "lon": 103.85, "origin": (1.3, 103.85)}
    homes = [products.Home(name="1 A ST", cls=rules.CLASS_HDB, lat=1.3, **row)]
    buildings.add_name("One", place(1.3, 103.85))
    buildings.add_name("Two", place(1.3001, 103.85))
    assert (footprints.name_estates(homes, buildings), homes[0].alt) == (0, "")


def test_a_project_takes_the_blocks_listed_for_it(monkeypatch: pytest.MonkeyPatch) -> None:
    buildings = Buildings()
    for key, lat in [("own", 1.3), ("twin", 1.301), ("office", 1.302)]:
        buildings.add_outline(place(lat, 103.85).buffer(20), 140, key)
    row: dict[str, Any] = {"row": {}, "area": "", "alt": "", "lease_end": None}
    row |= {"sales": [], "rents": [], "tx_ids": [], "lon": 103.85, "origin": (1.3, 103.85)}
    homes = [products.Home(name="TWIN PARK", cls=rules.CLASS_CONDO, lat=1.3, **row)]
    monkeypatch.setattr(footprints, "KNOWN_BLOCKS", {"TWIN PARK": [(1.301, 103.85)]})
    built, counts = footprints.build_footprints(homes, buildings)
    assert [(s["b"], s["q"]) for s in built["shapes"]] == [("own", 0), ("twin", 2)]
    assert counts["footprints_more_blocks"] == 1


def test_packed_outline_keeps_its_corners() -> None:
    assert pack([[103.85, 1.3], [103.850002, 1.3], [103.85, 1.299999], [103.85, 1.3]]) == [
        *(103850000, 1300000),
        *(2, 0),
        *(-2, -1),
    ]


# Spec: REQ-property-map-data-products-002


def block_rows(*names: str, **extra: Any) -> list[dict[str, Any]]:
    return [{"project": n, "lat": None, "lon": None, **extra} for n in names]


def test_blocks_are_split_by_the_name_in_each_transaction() -> None:
    record = {"canonical_name": "1 A ST", "lat": 1.3, "lon": 103.8}
    blocks = split_blocks([(record, block_rows("1 A ST", "2  a st", "2 A ST"))])
    assert [(b.name, len(b.rows), b.split, b.point_known) for b in blocks] == [
        ("1 A ST", 1, False, True),
        ("2 A ST", 2, True, False),
    ]


def test_a_split_block_uses_its_own_stated_point() -> None:
    record = {"canonical_name": "1 A ST", "lat": 1.3, "lon": 103.8}
    (_, block) = split_blocks([(record, block_rows("2 A ST", lat=1.31, lon=103.81))])
    assert (block.point, block.point_known) == ((1.31, 103.81), True)


def test_house_numbers_must_be_unambiguous() -> None:
    buildings = Buildings()
    buildings.add_address("12a", 1.300, 103.8)
    buildings.add_address("12A", 1.3001, 103.8)  # the same place, mapped twice
    assert buildings.address_near("12A", 1.301, 103.8, 600) == (1.300, 103.8)
    assert buildings.address_near("12A", 1.310, 103.8, 600) is None
    buildings.add_address("12A", 1.302, 103.8)
    assert buildings.address_near("12A", 1.301, 103.8, 600) is None


def test_a_house_number_must_fit_its_street() -> None:
    names = ["1 A ST", "1 B ST", "2 B ST", "3 B ST"]
    fits = street_check(names, [(1.300, 103.8), (1.3025, 103.8), (1.3026, 103.8), (1.3027, 103.8)])
    assert fits("9 A ST", (1.3005, 103.8))
    assert not fits("9 A ST", (1.3020, 103.8))  # other streets' blocks are nearer
    assert not fits("9 B ST", (1.3080, 103.8))  # its street is too far


def test_merged_city_record_becomes_three_homes(
    index: dict[str, Any], manifest: dict[str, Any]
) -> None:
    own, placed, unplaced = (record(index, f"30{n}-sample-dr") for n in (1, 2, 3))
    assert [h["loc"] for h in (own, placed, unplaced)] == [0, 0, 1]
    assert (placed["lat"], placed["lon"]) == (1.3392, 103.8462)
    assert (unplaced["lat"], unplaced["lon"]) == (own["lat"], own["lon"])
    assert [h["lease_end"] for h in (own, placed, unplaced)] == [2089, 2100, 2100]
    assert [h["sale_n"] for h in (own, placed, unplaced)] == [3, 3, 2]
    counts = manifest["counts"]
    assert [counts[k] for k in ("homes_split", "split_located", "split_approx")] == [3, 1, 1]


def test_place_scores_do_not_travel_far() -> None:
    source = load_source(CITY)
    buildings = load_geojson(CITY / "buildings.geojson")
    for row in source.transactions:
        if row["project"] == "302 SAMPLE DR":
            row["lat"], row["lon"] = 1.3420, 103.8450  # 330 m from the record
    built = products.build(source, buildings)
    signals = built.products["home_signals"]
    by_code = dict(zip((d["code"] for d in signals["dims"]), signals["scores"], strict=True))
    at = {h.id: i for i, h in enumerate(built.homes)}
    # 302 moved >300 m from parent origin: no signals at all.
    assert {s[at["302-sample-dr"]] for s in signals["scores"]} == {None}
    # 303 is a split home standing at parent origin: location signals stay, but
    # parent value_for_money must never be inherited by a split home.
    assert by_code["value_for_money"][at["303-sample-dr"]] is None
    assert all(
        scores[at["303-sample-dr"]] is not None
        for code, scores in by_code.items()
        if code != "value_for_money"
    )
    # riverwalk-suites-ii is a split private home with failed location: no value_for_money either.
    assert {s[at["riverwalk-suites-ii"]] for s in signals["scores"]} == {None}


def test_every_linked_hdb_transaction_names_its_home(
    city: Path, manifest: dict[str, Any], index: dict[str, Any]
) -> None:
    """Spec: REQ-property-map-data-products-011."""
    named = {t["transaction_id"]: t["project"] for t in load_source(CITY).transactions}
    built = products.build(load_source(CITY))
    hdb = [h for h in built.homes if h.cls == rules.CLASS_HDB]
    assert all(named[tx] == h.name for h in hdb for tx in h.tx_ids)
    names = dict(zip(home_ids(index), index["homes"]["name"], strict=True))
    root = city / manifest["revision"] / "catalog"
    for page in (read(root / "hdb_resale-0.json.gz"), read(root / "hdb_rentals-0.json.gz")):
        home, name = page["columns"].index("home"), page["columns"].index("name")
        assert page["rows"]
        assert all(names[r[home]] == r[name] for r in page["rows"])


def test_ids_are_readable_and_unique() -> None:
    assert unique_ids(["THE OAK", "THE-OAK", "D'LEEDON", "CAFÉ 花园", "花园"]) == [
        "the-oak",
        "the-oak-2",
        "d-leedon",
        "cafe",
        "home",
    ]


def test_ids_are_rebuilt_from_names(index: dict[str, Any]) -> None:
    names = ["The Oak", "The-Oak", "花园", "D'Leedon"]
    ids = unique_ids(names)
    assert id_exceptions(names, ids) == {"1": "the-oak-2", "2": "home"}
    assert expand_ids(names, id_exceptions(names, ids)) == ids
    assert slug("  Ångström & Sons ½ ") == "angstrom-sons-1-2"
    assert list(index["homes"]["id"].values()) == ["the-oak-2"]


@pytest.mark.parametrize(
    ("said", "record_name", "same", "plural"),
    [
        ("SKYSUITES@ANSON", "Skysuites @ Anson", True, False),
        ("CITYSCAPE @FARRER PARK", "Cityscape at Farrer Park", True, False),
        ("KINGSVILLE", "KINGS VILLE", True, False),
        ("ELIZABETH TOWERS", "ELIZABETH TOWER", False, True),
        ("SEMBAWANG GARDENS ARCADE", "SEMBAWANG GARDEN ARCADE", False, True),
        ("THE ESTA", "THE VESTA", False, False),
        ("HUME PARK II", "HUME PARK I", False, False),
        ("GOLDWOOD GARDENS", "GOODWOOD GARDENS", False, False),
        ("KING ALBERT PARK", "1 KING ALBERT PARK", False, False),
        ("CORONATION VILLE", "CORONATION VILLAGE", False, False),
    ],
)
def test_project_names(said: str, record_name: str, same: bool, plural: bool) -> None:
    assert (project_key(said) == project_key(record_name)) is same
    assert differs_by_plural(said, record_name) is plural


def test_private_rows_go_to_the_project_they_name() -> None:
    """Spec: REQ-property-map-data-products-011."""

    def rows(project: str, address: str = "A Road") -> list[dict[str, Any]]:
        return [{"project": project, "address": address, "district": "09", "lat": None}]

    def one(name: str) -> dict[str, Any]:
        return {"canonical_name": name, "lat": 1.3, "lon": 103.8}

    filed = rows("ELM PARK") + rows("ELM PARKS") + rows("Oak  Hill") + rows("ELM PARK II")
    blocks, changes = split_projects([(one("ELM PARK"), filed), (one("OAK HILL"), [])])
    assert [(b.name, len(b.rows), b.split) for b in blocks] == [
        ("ELM PARK", 2, False),
        ("OAK HILL", 1, False),
        ("ELM PARK II", 1, True),
    ]
    assert dict(changes.kept) == {("ELM PARK", "ELM PARKS"): 1}
    partly = rows("ELM PARK") + rows("ELM PARKS") + rows("ELM PARKS", "B Road")
    blocks, _ = split_projects([(one("ELM PARK"), partly)])
    assert [(b.name, len(b.rows)) for b in blocks] == [("ELM PARK", 1), ("ELM PARKS", 2)]


def test_misfiled_private_rows_in_the_city(index: dict[str, Any], manifest: dict[str, Any]) -> None:
    second = record(index, "riverwalk-suites-ii")
    assert (second["loc"], second["sale_n"], second["area"]) == (2, 3, "D12")
    assert second["lease_end"] == 2119
    assert record(index, "riverwalk-suites")["sale_n"] == 3
    assert record(index, "kite-hill")["sale_n"] == 6
    assert record(index, "wren-court")["sale_n"] == 3
    assert record(index, "maple-gardens")["sale_n"] == 6
    counts = manifest["counts"]
    assert (counts["homes_split_private"], counts["tx_moved_private"]) == (1, 3)
    assert counts["split_failed"] == 1, "another project's point is not a location"
    assert counts["tx_kept_spelling_private"] == 3


def test_names_for_display() -> None:
    assert display_name("10A ANG MO KIO AVE 3") == "10A Ang Mo Kio Ave 3"
    assert display_name("THE COAST AT SENTOSA COVE II") == "The Coast at Sentosa Cove II"
    assert display_name("D'LEEDON") == "D'Leedon"
    assert display_name("100 C'WEALTH CRES") == "100 C'wealth Cres"


def test_new_database_keys_and_row_order_change_no_product() -> None:
    source = load_source(CITY)
    before = products.build(source, load_geojson(CITY / "buildings.geojson"))
    for row in [*source.transactions, *source.residential]:
        row["property_id"] = 100_000 - row["property_id"]
    source.transactions.reverse()
    source.residential.reverse()
    after = products.build(source, load_geojson(CITY / "buildings.geojson"))
    assert after.products == before.products
    assert after.shards == before.shards


def test_unlinked_transactions_are_counted(manifest: dict[str, Any]) -> None:
    assert manifest["counts"]["tx_unlinked"] == {"no_location": 2, "project_not_named": 3}


def test_figures_can_be_recalculated_from_published_transactions(
    city: Path, manifest: dict[str, Any], index: dict[str, Any]
) -> None:
    """Independent of the package's own rules, so a shared mistake cannot hide."""
    homes, entry = index["homes"], manifest["products"]["home_transactions"]
    ids = home_ids(index)
    assert ids == sorted(set(ids))
    seen = 0
    for shard in range(entry["shards"]):
        for key, t in read(city / entry["path"].format(shard=shard)).items():
            i, seen = int(key), seen + 1
            assert i % entry["shards"] == shard
            assert t["m"] == sorted(t["m"], reverse=True)
            for kind, name in ((0, "sale"), (1, "rent")):
                end = index["end_month"][f"{name}_{'private' if homes['cls'][i] else 'hdb'}"]
                ages = [
                    (end - m, a, z, b)
                    for m, k, a, z, b in zip(t["m"], t["k"], t["a"], t["z"], t["b"], strict=True)
                    if k == kind
                ]
                months = 12 if sum(x[0] < 12 for x in ages) >= 3 else 36
                used = [x for x in ages if x[0] < months]
                assert homes[f"{name}_n"][i] == len(used)
                assert homes[f"{name}_w"][i] == (months if used else 0)
                amount = homes["rent" if kind else "price"][i]
                psf = homes["rent_psf" if kind else "psf"][i]
                rates = [a / z for _, a, z, b in used if z and b < 2]
                assert (amount is None) == (not used)
                assert (psf is None) == (not rates)
                if used:
                    assert abs(amount - statistics.median(x[1] for x in used)) <= 0.5
                if rates:
                    limit = 0.0051 if kind else 0.51
                    assert abs(psf - statistics.median(rates)) <= limit
    assert seen == len(ids) == manifest["counts"]["homes"]


# Spec: REQ-property-map-data-products-004


def test_flat_types_have_their_own_figures(
    city: Path, manifest: dict[str, Any], index: dict[str, Any]
) -> None:
    i = home_ids(index).index("101-sample-lor-1")
    flat = read(city / manifest["products"]["home_flat_types"]["path"])
    assert flat["types"] == ["3 ROOM", "4 ROOM", "5 ROOM"]
    price = {}
    for kind in ("3 ROOM", "5 ROOM"):
        table = flat["by_type"][kind]
        at = table["homes"].index(i)
        assert (table["sale_n"][at], table["rent_n"][at]) == (3, 3)
        assert table["chg"][at] is not None
        assert table["yld"][at] is not None
        assert sum(year[at] for year in table["years"]["psf_n"]) == 6
        price[kind] = table["price"][at]
    assert price["5 ROOM"] > price["3 ROOM"] * 1.5
    assert index["homes"]["mixed"][i] == 1
    assert record(index, "115-sample-lor-1")["mixed"] == 0


def test_unknown_flat_type_counts_as_mixed() -> None:
    end: dict[str, int | None] = dict.fromkeys(products.MARKETS, END)
    assert products.figures(rules.CLASS_HDB, [sale(0)], [], end)["mixed"] == 1
    assert products.figures(rules.CLASS_CONDO, [sale(0)], [], end)["mixed"] == 0


# Spec: REQ-property-map-data-products-007


def test_expected_date_is_two_months_after_the_latest(manifest: dict[str, Any]) -> None:
    assert products.expected_by(2026 * 12 + 11) == "2027-02-28"
    assert products.expected_by(None) is None
    assert manifest["expected_by"]["sale_hdb"] == "2026-09-30"
    assert manifest["expected_by"]["rent_hdb"] == "2026-02-28"


# Spec: REQ-property-map-data-products-001


def test_same_input_gives_the_same_bytes(city: Path, tmp_path: Path) -> None:
    assert run([*CITY_ARGS, "--out", str(tmp_path)]) == 0
    first = {p.relative_to(city): p.read_bytes() for p in city.rglob("*") if p.is_file()}
    second = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert first == second


def test_manifest_describes_every_file(city: Path, manifest: dict[str, Any]) -> None:
    for name, entry in manifest["products"].items():
        if name != "home_transactions":
            raw = (city / entry["path"]).read_bytes()
            assert (len(raw), publish._sha(raw)) == (entry["bytes"], entry["sha256"])
    revision = city / manifest["revision"]
    catalog = read(revision / "catalog.json.gz")
    # The 22 datasets of the first catalog, plus home figures, place scores and outlines.
    assert len(catalog["datasets"]) == 25
    assert {d["group"] for d in catalog["datasets"]} == {g["id"] for g in catalog["groups"]}
    for dataset in catalog["datasets"]:
        assert dataset["sources"]
        assert sum(p["rows"] for p in dataset["pages"]) == dataset["row_count"]
        for page in dataset["pages"]:
            content = read(revision / page["path"])
            assert content["columns"] == [f["key"] for f in dataset["fields"]]
            assert all(len(r) == len(content["columns"]) for r in content["rows"])


def test_catalog_keeps_every_transaction(city: Path, manifest: dict[str, Any]) -> None:
    datasets = read(city / manifest["revision"] / "catalog.json.gz")["datasets"]
    market = [d for d in datasets if d["kind"] == "transactions"]
    assert sum(d["row_count"] for d in market) == manifest["counts"]["tx_total"]
    sales = next(d for d in market if d["id"] == "ura_sales")
    page = read(city / manifest["revision"] / sales["pages"][0]["path"])
    home = page["columns"].index("home")
    assert sum(r[home] is None for r in page["rows"]) == 5


def test_only_the_active_and_previous_revisions_stay(tmp_path: Path) -> None:
    seen = []
    for day in ("2026-07-21", "2026-08-21", "2026-08-21", "2026-09-21"):
        assert run([*CITY_ARGS, "--out", str(tmp_path), "--as-of", day]) == 0
        seen.append(json.loads((tmp_path / "manifest.json").read_text()))
    assert seen[1]["previous_revision"] == seen[0]["revision"]
    assert seen[2] == seen[1]
    kept = {p.name for p in tmp_path.iterdir() if p.is_dir() and p.name.startswith("rev-")}
    assert kept == {seen[1]["revision"], seen[3]["revision"]}


def test_failed_check_leaves_the_active_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: REQ-property-map-data-products-008."""
    assert run([*CITY_ARGS, "--out", str(tmp_path)]) == 0
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    monkeypatch.setattr(publish, "SHARD_LIMIT", 10)
    assert run([*CITY_ARGS, "--out", str(tmp_path), "--as-of", "2026-08-21"]) == 1
    assert "transaction shard 0" in capsys.readouterr().err
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_verification_notices_a_wrong_figure(city: Path, manifest: dict[str, Any]) -> None:
    root = city / manifest["revision"]
    files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.gz")}
    assert publish.verify_files(files) == []
    index = publish.decode(files["home-index.json.gz"])
    index["homes"]["sale_n"][0] += 1
    files["home-index.json.gz"] = publish.encode(index)
    assert len(publish.verify_files(files)) == 1


@pytest.mark.parametrize("dataset", ["hdb_resale", "ura_sales"])
def test_verification_notices_a_row_under_the_wrong_home(
    city: Path, manifest: dict[str, Any], dataset: str
) -> None:
    root = city / manifest["revision"]
    files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.gz")}
    path = f"catalog/{dataset}-0.json.gz"
    page = publish.decode(files[path])
    home, name = page["columns"].index("home"), page["columns"].index("name")
    next(r for r in page["rows"] if r[home])[name] = "Somewhere Else"
    encoded = publish.encode(page)
    files[path] = encoded
    # Keep catalog page byte count aligned so this test isolates the wrong-home link check.
    catalog = publish.decode(files["catalog.json.gz"])
    for ds in catalog["datasets"]:
        for p in ds["pages"]:
            if p["path"] == path:
                p["bytes"] = len(encoded)
    files["catalog.json.gz"] = publish.encode(catalog)
    (problem,) = publish.verify_files(files)
    assert "Somewhere Else is linked to" in problem


# --- Wave 1 regression tests (S4-01, G3, S4-02, S4-04, S4-05, S4-07, tasks.md 7.6) ---


def test_open_ended_rental_bounds_excluded_from_area_and_distinguished() -> None:
    assert rules.rental_area_kind(30 * rules.SQFT_PER_SQM) == rules.AREA_OPEN_LOW
    assert rules.rental_area_kind(50 * rules.SQFT_PER_SQM) == rules.AREA_OPEN_LOW
    assert rules.rental_area_kind(100 * rules.SQFT_PER_SQM) == rules.AREA_OPEN_LOW
    assert rules.rental_area_kind(300 * rules.SQFT_PER_SQM) == rules.AREA_OPEN_BAND
    assert rules.rental_area_kind(95 * rules.SQFT_PER_SQM) == rules.AREA_BAND
    assert rules.rental_area_kind(100 * rules.SQFT_PER_SQM, "<=100") == rules.AREA_OPEN_LOW
    assert rules.rental_area_kind(50 * rules.SQFT_PER_SQM, "<50") == rules.AREA_OPEN_LOW
    assert rules.rental_area_kind(300 * rules.SQFT_PER_SQM, ">300") == rules.AREA_OPEN_BAND

    # Open lower and open upper bounds produce no PSF and must not skew typical size or yield.
    open_low = Tx(END, True, 3000, 1076, rules.AREA_OPEN_LOW, "", "")
    open_high = Tx(END - 1, True, 9000, 3229, rules.AREA_OPEN_BAND, "", "")
    assert open_low.psf is None
    assert open_high.psf is None

    known_rents = [rent(b, amount=3000, area=1000) for b in (0, 1, 2)]
    all_open = [open_high, open_high, open_high, open_low]
    assert rules.figure(all_open, END).area is None
    assert rules.figure(all_open, END).psf is None

    # 3 known 1000 sqft rentals + 4 open >300 sqm (3229 sqft) bounds:
    # median area stays 1000 (not skewed to 3229), so private_yield passes the 25% gate.
    mixed_rent = rules.figure([*known_rents, *all_open], END)
    assert mixed_rent.area == 1000.0
    assert mixed_rent.psf == 3.0
    sales_fig = rules.figure([sale(b, psf=1000, area=1000) for b in (0, 1, 2)], END)
    assert rules.private_yield(sales_fig, mixed_rent) == pytest.approx(0.036)

    # Fewer than MIN_SAMPLE known-size rentals alongside open bounds leaves area as None.
    thin_rent = rules.figure([rent(0, amount=3000, area=1000), *all_open], END)
    assert thin_rent.area is None
    assert thin_rent.psf is None


def test_change_guards_non_positive_medians_without_assertion() -> None:
    zero_after = [Tx(END - b, False, 0, 1000, rules.AREA_EXACT, "", "") for b in (0, 1, 2)]
    zero_before = [Tx(END - b, False, 0, 1000, rules.AREA_EXACT, "", "") for b in (12, 13, 14)]
    result = rules.change(zero_after + zero_before, END)
    assert result == rules.Change(None, 3, 3, False)


def test_hdb_non_split_home_falls_back_to_lease_end_from_sales() -> None:
    source = load_source(CITY)
    target = next(r for r in source.residential if r["canonical_name"] == "101 SAMPLE LOR 1")
    target["lease_commence_year"] = None
    target["lease_total_years"] = None
    for tx in source.transactions:
        if tx["property_id"] == target["property_id"] and not tx.get("rent_sgd"):
            tx["tenure"] = "70 years 00 months"
            tx["contract_date"] = "2025-06-01"
    built = products.build(source)
    home = next(h for h in built.homes if h.name == "101 SAMPLE LOR 1")
    assert not home.split
    assert home.lease_end == 2095


def test_split_block_ignores_partial_coordinates() -> None:
    record_row = {"canonical_name": "1 A ST", "lat": 1.3, "lon": 103.8}
    rows = [{"project": "2 A ST", "lat": 1.31, "lon": None}]
    (_, split_block) = split_blocks([(record_row, rows)])
    assert split_block.point == (1.3, 103.8)
    assert split_block.point_known is False


def test_primary_schools_product_and_flat_type_change_fields(
    city: Path, manifest: dict[str, Any]
) -> None:
    assert "primary_schools" in manifest["products"]
    schools_payload = read(city / manifest["products"]["primary_schools"]["path"])
    assert schools_payload["version"] == 1
    names = [s["name"] for s in schools_payload["schools"]]
    assert names == sorted(names)
    assert len(names) == 2
    assert all("lat" in s and "lon" in s for s in schools_payload["schools"])

    flat = read(city / manifest["products"]["home_flat_types"]["path"])
    for table in flat["by_type"].values():
        assert set(("chg_n0", "chg_n1", "chg_mix")) <= set(table)
        for col in ("chg_n0", "chg_n1", "chg_mix"):
            assert len(table[col]) == len(table["homes"])


def test_catalog_credits_all_signal_sources_and_dates_osm_amenities() -> None:
    source = load_source(CITY)
    built = products.build(source)
    basemap_meta = {"source_build": "20261223", "bbox": [103.55, 1.13, 104.15, 1.5], "bytes": 1024}
    entries = {
        entry["id"]: entry
        for entry, _ in publish.build_catalog(source, built, "2026-12-24", basemap_meta)
    }
    signal_sources = {s["label"] for s in entries["home_signals"]["sources"]}
    required_sources = (
        "LTA DataMall",
        "URA REALIS",
        "data.gov.sg (HDB)",
        "data.gov.sg (MOE)",
        "data.gov.sg (NEA)",
        "data.gov.sg (ECDA)",
        "data.gov.sg (SPF)",
        "OpenStreetMap",
    )
    for required in required_sources:
        assert required in signal_sources
    for osm_id in ("parks", "supermarkets"):
        assert entries[osm_id]["date"] == "2026-12-23"
        assert "age is unknown" not in (entries[osm_id]["note"] or "")


def test_verify_files_catches_missing_homes_product_drift_and_catalog_errors(
    city: Path, manifest: dict[str, Any]
) -> None:
    root = city / manifest["revision"]
    base_files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.gz")}
    assert publish.verify_files(base_files) == []

    # 1. Dropped home from shard + trends drift + signals out of bounds + catalog missing page
    # all collected in a single verify_files() pass without aborting early.
    broken = dict(base_files)
    shard0 = publish.decode(broken["tx/0.json.gz"])
    shard0.pop("0")
    broken["tx/0.json.gz"] = publish.encode(shard0)

    trends = publish.decode(broken["home-trends.json.gz"])
    trends["psf_n"][0][1] += 99
    broken["home-trends.json.gz"] = publish.encode(trends)

    signals = publish.decode(broken["home-signals.json.gz"])
    signals["scores"][0][0] = 150
    broken["home-signals.json.gz"] = publish.encode(signals)

    fp = publish.decode(broken["home-footprints.json.gz"])
    fp["shapes"][0]["i"] = 999_999
    broken["home-footprints.json.gz"] = publish.encode(fp)

    flat = publish.decode(broken["home-flat-types.json.gz"])
    first_kind = flat["types"][0]
    flat["by_type"][first_kind]["chg_n0"][-1] += 5
    broken["home-flat-types.json.gz"] = publish.encode(flat)

    broken.pop("catalog/parks-0.json.gz")

    problems = publish.verify_files(broken)
    joined = "\n".join(problems)
    assert "missing 1 home(s) from transaction shards" in joined
    assert "home_trends.psf_n" in joined
    assert "home_signals.scores[0]" in joined
    assert "home_footprints.shapes[0]" in joined
    assert f"home_flat_types[{first_kind}]" in joined
    assert "catalog/parks-0.json.gz" in joined


def test_verify_files_catches_home_in_wrong_shard_and_catalog_byte_mismatch(
    city: Path, manifest: dict[str, Any]
) -> None:
    root = city / manifest["revision"]
    files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.gz")}
    shard0 = publish.decode(files["tx/0.json.gz"])
    shard1 = publish.decode(files["tx/1.json.gz"])
    shard1["0"] = shard0.pop("0")
    files["tx/0.json.gz"] = publish.encode(shard0)
    files["tx/1.json.gz"] = publish.encode(shard1)

    catalog = publish.decode(files["catalog.json.gz"])
    catalog["datasets"][0]["pages"][0]["bytes"] += 17
    files["catalog.json.gz"] = publish.encode(catalog)

    problems = publish.verify_files(files)
    joined = "\n".join(problems)
    assert "expected shard 0" in joined
    assert "catalog declares" in joined


def test_shared_fonts_heals_truncated_existing_file(tmp_path: Path) -> None:
    src_fonts = tmp_path / "src_fonts"
    pbf = src_fonts / "Noto Sans Regular" / "0-255.pbf"
    pbf.parent.mkdir(parents=True)
    pbf.write_bytes(b"valid-glyph-payload-12345")

    out = tmp_path / "out"
    rel = publish._shared_fonts(out, src_fonts)
    target = out / rel / "Noto Sans Regular" / "0-255.pbf"
    assert target.read_bytes() == b"valid-glyph-payload-12345"

    # Corrupt/truncate existing copy on disk; _shared_fonts must detect SHA mismatch and heal it.
    target.write_bytes(b"cut")
    rel2 = publish._shared_fonts(out, src_fonts)
    assert rel2 == rel
    assert target.read_bytes() == b"valid-glyph-payload-12345"


def test_compare_with_previous_catches_anomalies_and_respects_allow_flag() -> None:
    prev_manifest = {
        "end_month": {"sale_hdb": 24318, "sale_private": 24318},
        "counts": {"homes": 1000, "tx_total": 10000, "tx_unlinked": {"no_location": 100}},
    }
    prev_index = {"homes": {"psf": [1000, 1200, 1400]}}

    # Healthy next revision: no anomalies.
    healthy_manifest = {
        "end_month": {"sale_hdb": 24319, "sale_private": 24318},
        "counts": {"homes": 990, "tx_total": 10200, "tx_unlinked": {"no_location": 120}},
    }
    healthy_index = {"homes": {"psf": [1050, 1250, 1450]}}
    assert publish.compare_with_previous(
        prev_manifest, healthy_manifest, prev_index, healthy_index
    ) == []

    # Anomalous revision hitting all 4 guards.
    bad_manifest = {
        "end_month": {"sale_hdb": 24317, "sale_private": None},
        "counts": {"homes": 800, "tx_total": 10000, "tx_unlinked": {"no_location": 1200}},
    }
    bad_index = {"homes": {"psf": [2200, 2400, 2600]}}
    anomalies = publish.compare_with_previous(prev_manifest, bad_manifest, prev_index, bad_index)
    joined = "\n".join(anomalies)
    assert "end_month regressed for sale_hdb" in joined
    assert "end_month regressed for sale_private" in joined
    assert "home count dropped" in joined
    assert "unlinked transaction rate spiked" in joined
    assert "island median PSF jumped" in joined

    # Explicitly bypassed with allow_anomaly=True.
    assert (
        publish.compare_with_previous(
            prev_manifest, bad_manifest, prev_index, bad_index, allow_anomaly=True
        )
        == []
    )


def test_publish_blocks_anomalous_revision_until_allowed(tmp_path: Path) -> None:
    source = load_source(CITY)
    first_manifest, _ = publish.publish(source, tmp_path, as_of="2026-07-21")
    before = (tmp_path / "manifest.json").read_bytes()

    # Drop half the homes in the next source -> triggers home-count floor guard.
    shrunk = load_source(CITY)
    kept_ids = {r["property_id"] for r in shrunk.residential[:20]}
    shrunk.residential = [r for r in shrunk.residential if r["property_id"] in kept_ids]
    shrunk.transactions = [t for t in shrunk.transactions if t["property_id"] in kept_ids]
    with pytest.raises(publish.VerificationError, match="anomaly"):
        publish.publish(shrunk, tmp_path, as_of="2026-08-21")
    assert (tmp_path / "manifest.json").read_bytes() == before

    # Explicit bypass publishes cleanly.
    second_manifest, _ = publish.publish(shrunk, tmp_path, as_of="2026-08-21", allow_anomaly=True)
    assert second_manifest["previous_revision"] == first_manifest["revision"]


def test_nearest_prefers_real_block_over_closer_guard_house_or_part() -> None:
    buildings = Buildings()
    # Tiny guard house (36 m²) 3 m east of point, real block (~600 m²) 8 m west of point.
    buildings.add_outline(place(1.3000, 103.85005).buffer(3.0), 4, "guard-house")
    buildings.add_outline(place(1.3000, 103.84980).buffer(14.0), 40, "real-block")
    buildings.add_outline(place(1.3000, 103.84998).buffer(10.0), 80, "tower-part", part=True)

    found = buildings.nearest(1.3000, 103.8500)
    assert found is not None
    assert buildings.keys[found[0]] == "real-block"


def test_footprints_traverse_tower_to_podium_and_sibling_towers() -> None:
    buildings = Buildings()
    # Large podium (radius 30 m -> ~2820 m²) with two whole-outline towers standing on it
    # (each radius 10 m -> ~314 m² >= BLOCK_MIN_M2). Because tower-a is smaller than podium,
    # nearest() selects tower-a; traversal must climb tower-a -> podium -> sibling tower-b.
    podium = place(1.3000, 103.8500).buffer(30.0)
    tower_a = place(1.3001, 103.8499).buffer(10.0)
    tower_b = place(1.2999, 103.8501).buffer(10.0)
    assert tower_a.intersection(podium).area > tower_a.area / 2
    assert tower_b.intersection(podium).area > tower_b.area / 2
    buildings.add_outline(podium, 18, "podium")
    buildings.add_outline(tower_a, 120, "tower-a", floor=18)
    buildings.add_outline(tower_b, 110, "tower-b", floor=18)

    row: dict[str, Any] = {"row": {}, "area": "", "alt": "", "lease_end": None}
    row |= {"sales": [], "rents": [], "tx_ids": [], "origin": (1.3001, 103.8499)}
    home = products.Home(
        name="SKY PODIUM", cls=rules.CLASS_CONDO, lat=1.3001, lon=103.8499, **row
    )
    nearest = buildings.nearest(home.lat, home.lon)
    assert nearest is not None and buildings.keys[nearest[0]] == "tower-a"

    built, _ = footprints.build_footprints([home], buildings)
    matched_keys = {s["b"] for s in built["shapes"]}
    assert matched_keys == {"podium", "tower-a", "tower-b"}


def test_unnamed_site_multi_tower_and_courtyard_fallback() -> None:
    buildings = Buildings()
    # Unnamed residential site (~20,000 m²) with 3 condo blocks + 1 tiny guard house.
    site_poly = place(1.3000, 103.8500).buffer(80.0)
    buildings.add_site(site_poly)
    buildings.add_outline(place(1.3003, 103.8497).buffer(14.0), 60, "blk-1")
    buildings.add_outline(place(1.3003, 103.8503).buffer(14.0), 60, "blk-2")
    buildings.add_outline(place(1.2997, 103.8500).buffer(14.0), 60, "blk-3")
    buildings.add_outline(place(1.2994, 103.8500).buffer(3.0), 4, "guard")

    # Home point lands in the courtyard (>15 m from every block wall) inside the unnamed site.
    row: dict[str, Any] = {"row": {}, "area": "", "alt": "", "lease_end": None}
    row |= {"sales": [], "rents": [], "tx_ids": [], "origin": (1.3000, 103.8500)}
    courtyard_condo = products.Home(
        name="COURTYARD VIEW", cls=rules.CLASS_CONDO, lat=1.3000, lon=103.8500, **row
    )
    nearest = buildings.nearest(courtyard_condo.lat, courtyard_condo.lon)
    assert nearest is not None and nearest[1] > footprints.NEAR_LIMIT_M

    built, counts = footprints.build_footprints([courtyard_condo], buildings)
    assert {s["b"] for s in built["shapes"]} == {"blk-1", "blk-2", "blk-3"}
    assert all(s["q"] == footprints.SAME_SITE for s in built["shapes"])
    assert counts["footprints_site"] == 1
    assert counts["footprints_more_blocks"] == 2
    assert counts["footprints_none"] == 0

    # Oversized unnamed site (> 80,000 m²) must NOT be claimed.
    huge = Buildings()
    huge.add_site(place(1.3000, 103.8500).buffer(200.0))  # ~125,000 m²
    huge.add_outline(place(1.3003, 103.8497).buffer(14.0), 60, "blk-1")
    huge.add_outline(place(1.3003, 103.8503).buffer(14.0), 60, "blk-2")
    assert footprints.find_sites([courtyard_condo], huge) == {}

    # HDB home on an unnamed site must NOT claim all site blocks.
    hdb_home = products.Home(
        name="101 SAMPLE ST", cls=rules.CLASS_HDB, lat=1.3000, lon=103.8500, **row
    )
    assert footprints.find_sites([hdb_home], buildings) == {}

    # Shared unnamed site where an adjacent home already claimed one block must NOT be inherited.
    adj_home = products.Home(
        name="NEIGHBOUR CONDO", cls=rules.CLASS_CONDO, lat=1.3003, lon=103.8497, **row
    )
    # Place adj_home outside the site polygon? Simulate pre-claimed block directly via claimed arg.
    assert footprints.find_sites([courtyard_condo], buildings, claimed={"blk-1": 99}) == {}
    # And if adj_home stands outside the site (just within 15 m of blk-1) and claims blk-1,
    # courtyard_condo must not inherit the shared unnamed site.
    border_buildings = Buildings()
    border_buildings.add_site(place(1.3000, 103.8500).buffer(50.0))
    border_buildings.add_outline(place(1.30035, 103.8500).buffer(14.0), 60, "edge-blk")
    border_buildings.add_outline(place(1.29970, 103.8500).buffer(14.0), 60, "inner-blk")
    outside_home = products.Home(
        name="OUTSIDE CONDO", cls=rules.CLASS_CONDO, lat=1.30052, lon=103.8500, **row
    )
    assert border_buildings.site_at(place(outside_home.lat, outside_home.lon)) is None
    assert border_buildings.site_at(place(courtyard_condo.lat, courtyard_condo.lon)) == 0
    built_border, _ = footprints.build_footprints([courtyard_condo, outside_home], border_buildings)
    assert {s["i"] for s in built_border["shapes"]} == {1}
    assert adj_home.cls == rules.CLASS_CONDO


def test_verify_footprints_allows_multipolygon_same_home_rejects_cross_home_and_non_int(
    city: Path, manifest: dict[str, Any]
) -> None:
    root = city / manifest["revision"]
    base_files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.gz")}

    # 1. MultiPolygon building (same integer b emitted twice for the SAME home) is valid.
    multi = dict(base_files)
    fp = publish.decode(multi["home-footprints.json.gz"])
    first_shape = dict(fp["shapes"][0])
    fp["shapes"].append(dict(first_shape))
    multi["home-footprints.json.gz"] = publish.encode(fp)
    assert publish.verify_files(multi) == []

    # 2. Same building key b claimed by TWO DIFFERENT homes must fail.
    cross = dict(base_files)
    fp_cross = publish.decode(cross["home-footprints.json.gz"])
    other_home = next(s["i"] for s in fp_cross["shapes"] if s["i"] != first_shape["i"])
    fp_cross["shapes"].append({**first_shape, "i": other_home})
    cross["home-footprints.json.gz"] = publish.encode(fp_cross)
    cross_problems = publish.verify_files(cross)
    assert any("duplicates building key" in p and "across homes" in p for p in cross_problems)

    # 3. Non-integer (string) building key breaks MapLibre match filter and must fail.
    str_key = dict(base_files)
    fp_str = publish.decode(str_key["home-footprints.json.gz"])
    fp_str["shapes"][0]["b"] = "buildings:1:2:0"
    str_key["home-footprints.json.gz"] = publish.encode(fp_str)
    str_problems = publish.verify_files(str_key)
    assert any("non-integer building key" in p for p in str_problems)


def test_verify_flat_types_rejects_missing_required_column_and_whitespace_school_name(
    city: Path, manifest: dict[str, Any]
) -> None:
    root = city / manifest["revision"]
    files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.gz")}
    flat = publish.decode(files["home-flat-types.json.gz"])
    first_kind = flat["types"][0]
    flat["by_type"][first_kind].pop("chg_n0")
    files["home-flat-types.json.gz"] = publish.encode(flat)
    problems = publish.verify_files(files)
    assert any("missing required column chg_n0" in p for p in problems)

    # Whitespace-only school names must be filtered out of primary_schools product,
    # and boolean coordinates must be rejected by verify_files.
    source = load_source(CITY)
    source.amenities.append(
        {
            "amenity_id": 999,
            "facility_type": "primary_school",
            "name": "   ",
            "lat": 1.33,
            "lon": 103.85,
            "status": "operational",
            "source_system": "invented",
        }
    )
    built = products.build(source)
    assert all(s["name"] for s in built.products["primary_schools"]["schools"])
    assert len(built.products["primary_schools"]["schools"]) == 2

    bool_files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.gz")}
    ps = publish.decode(bool_files["primary-schools.json.gz"])
    ps["schools"][0]["lat"] = True
    bool_files["primary-schools.json.gz"] = publish.encode(ps)
    assert any(
        "primary_schools.schools[0] is malformed" in p
        for p in publish.verify_files(bool_files)
    )


# --- Wave 2 feature tests (P5 nearby_amenities, M2+S4 home_rent_slices, D2 diagnostics) ---


def test_nearby_amenities_extraction_dedup_filtering_and_optional_omission(
    city: Path, manifest: dict[str, Any], tmp_path: Path
) -> None:
    assert "nearby_amenities" in manifest["products"]
    assert manifest["products"]["nearby_amenities"]["version"] == 1
    payload = read(city / manifest["products"]["nearby_amenities"]["path"])
    assert payload["version"] == 1
    items = payload["items"]
    assert [(x["kind"], x["name"]) for x in items] == [
        ("hawker", "SAMPLE HAWKER CENTRE 6"),
        ("mall", "SAMPLE SHOPPING MALL 7"),
        ("park", "SAMPLE PARK 11"),
        ("supermarket", "SAMPLE SUPERMARKET 8"),
    ]

    # Whitespace stripping, case/precision deduplication, bad-coord & blank filtering,
    # and invariance under input reordering.
    source = load_source(CITY)
    source.amenities = [
        {
            "facility_type": "hawker_centre",
            "name": "  Maxwell  Food Centre  ",
            "lat": 1.280301,
            "lon": 103.844901,
        },
        {
            "facility_type": "hawker_centre",
            "name": "MAXWELL FOOD CENTRE",
            "lat": 1.280304,
            "lon": 103.844904,
        },
        {
            "facility_type": "shopping_mall",
            "name": "   ",
            "lat": 1.30,
            "lon": 103.85,
        },
        {
            "facility_type": "shopping_mall",
            "name": None,
            "lat": 1.30,
            "lon": 103.85,
        },
        {
            "facility_type": "supermarket",
            "name": "Bool Lat Mart",
            "lat": True,
            "lon": 103.85,
        },
        {
            "facility_type": "park",
            "name": "Johor Park",
            "lat": 1.55,
            "lon": 103.85,
        },
        {
            "facility_type": "park",
            "name": "Batam Park",
            "lat": 1.05,
            "lon": 103.85,
        },
        {
            "facility_type": "park",
            "name": "Far East Park",
            "lat": 1.35,
            "lon": 104.30,
        },
        {
            "facility_type": "park",
            "name": "NaN Park",
            "lat": float("nan"),
            "lon": 103.85,
        },
        {
            "facility_type": "hospital",
            "name": "Ignored Hospital",
            "lat": 1.32,
            "lon": 103.84,
        },
        {
            "facility_type": "park",
            "name": "  Bishan-Ang Mo Kio Park ",
            "lat": 1.362123,
            "lon": 103.845678,
        },
    ]
    built_forward = products.build(source)
    source.amenities.reverse()
    built_reversed = products.build(source)
    assert built_forward.products["nearby_amenities"] == built_reversed.products["nearby_amenities"]
    assert built_forward.products["nearby_amenities"] == {
        "version": 1,
        "items": [
            {"name": "MAXWELL FOOD CENTRE", "kind": "hawker", "lat": 1.2803, "lon": 103.8449},
            {
                "name": "Bishan-Ang Mo Kio Park",
                "kind": "park",
                "lat": 1.36212,
                "lon": 103.84568,
            },
        ],
    }

    # Optionality: omit nearby_amenities completely when no valid neighborhood amenities exist.
    empty_source = load_source(CITY)
    empty_source.amenities = [
        a for a in empty_source.amenities if a["facility_type"] == "primary_school"
    ]
    empty_manifest, _ = publish.publish(empty_source, tmp_path / "no-amenities", as_of="2026-07-21")
    assert "nearby_amenities" not in empty_manifest["products"]
    assert not (
        tmp_path / "no-amenities" / empty_manifest["revision"] / "nearby-amenities.json.gz"
    ).exists()


def test_verify_nearby_amenities_rejects_tamper_and_registration_drift(
    city: Path, manifest: dict[str, Any], tmp_path: Path
) -> None:
    root = city / manifest["revision"]
    base_files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.gz")}
    assert publish.verify_files(base_files) == []

    def check_tamper(mutate: Any) -> list[str]:
        files = dict(base_files)
        payload = publish.decode(files["nearby-amenities.json.gz"])
        mutate(payload)
        files["nearby-amenities.json.gz"] = publish.encode(payload)
        return publish.verify_files(files)

    assert any("malformed" in p for p in check_tamper(lambda d: d.__setitem__("version", 2)))
    assert any("malformed" in p for p in check_tamper(lambda d: d.__setitem__("version", True)))
    assert any(
        "omitted when empty" in p for p in check_tamper(lambda d: d.__setitem__("items", []))
    )
    assert any(
        "items[0] is malformed" in p
        for p in check_tamper(lambda d: d["items"][0].__setitem__("kind", "hospital"))
    )
    assert any(
        "items[0] is malformed" in p
        for p in check_tamper(lambda d: d["items"][0].__setitem__("lat", True))
    )
    assert any(
        "items[0] is malformed" in p
        for p in check_tamper(lambda d: d["items"][0].__setitem__("lon", False))
    )
    assert any(
        "items[0] is malformed" in p
        for p in check_tamper(lambda d: d["items"][0].__setitem__("lat", 1.65))
    )
    assert any(
        "items[0] is malformed" in p
        for p in check_tamper(lambda d: d["items"][0].__setitem__("name", "   "))
    )
    assert any(
        "items[0] is malformed" in p
        for p in check_tamper(lambda d: d["items"][0].__setitem__("name", " Unstripped "))
    )
    assert any(
        "duplicates" in p
        for p in check_tamper(
            lambda d: d["items"].append({**d["items"][0], "name": d["items"][0]["name"].lower()})
        )
    )
    assert any(
        "out of deterministic order" in p
        for p in check_tamper(lambda d: d["items"].reverse())
    )

    # Registration parity in check_site: unregistered file on disk or manifest version drift.
    site = tmp_path / "site"
    homes_dir = site / "homes"
    (site / "index.html").parent.mkdir(parents=True)
    (site / "index.html").write_text('<script src="/assets/index.js"></script>')
    src = load_source(CITY)
    site_manifest, _ = publish.publish(src, homes_dir, as_of="2026-07-21")
    unreg_manifest = json.loads((homes_dir / "manifest.json").read_text())
    unreg_manifest["products"].pop("nearby_amenities")
    (homes_dir / "manifest.json").write_text(json.dumps(unreg_manifest))
    problems = publish.check_site(site, "/")
    assert any(
        "nearby-amenities.json.gz is present but nearby_amenities is not registered" in p
        for p in problems
    )

    bad_ver_manifest = json.loads(json.dumps(site_manifest))
    bad_ver_manifest["products"]["nearby_amenities"]["version"] = True
    (homes_dir / "manifest.json").write_text(json.dumps(bad_ver_manifest))
    problems_ver = publish.check_site(site, "/")
    assert any("nearby_amenities version" in p for p in problems_ver)

    # Boolean "version": true inside a gzipped payload (even with matching sha256/bytes and
    # manifest version 1) must be rejected by check_site().
    sig_path = homes_dir / site_manifest["products"]["home_signals"]["path"]
    sig_payload = publish.decode(sig_path.read_bytes())
    sig_payload["version"] = True
    tampered_sig_raw = publish.encode(sig_payload)
    sig_path.write_bytes(tampered_sig_raw)
    bool_payload_manifest = json.loads(json.dumps(site_manifest))
    bool_payload_manifest["products"]["home_signals"]["bytes"] = len(tampered_sig_raw)
    bool_payload_manifest["products"]["home_signals"]["sha256"] = publish._sha(tampered_sig_raw)
    (homes_dir / "manifest.json").write_text(json.dumps(bool_payload_manifest))
    problems_bool_payload = publish.check_site(site, "/")
    assert any(
        "home_signals version True does not match manifest 1" in p
        for p in problems_bool_payload
    )


def test_home_rent_slices_rent_change_rules_and_open_bound_exclusion() -> None:
    # 1. Private bounded rpsf change (no mix shift).
    before_bounded = [rent(b, amount=3000, area=1000) for b in (12, 16, 20)]
    after_bounded = [rent(b, amount=3300, area=1000) for b in (0, 4, 8)]
    move = rules.rent_change(before_bounded + after_bounded, END)
    assert move.value == pytest.approx(0.1)
    assert (move.before, move.after, move.mix_changed) == (3, 3, False)

    # 2. >15% floor-area mix shift across windows sets mix_changed=True; 15% does not.
    after_15 = [rent(b, amount=3795, area=1150) for b in (0, 4, 8)]
    after_20 = [rent(b, amount=3960, area=1200) for b in (0, 4, 8)]
    assert rules.rent_change(before_bounded + after_15, END).mix_changed is False
    assert rules.rent_change(before_bounded + after_20, END).mix_changed is True

    # 3. Open-ended bounds (both >300 sqm and <=100 sqm) are excluded from PSF and area mix.
    open_high = [Tx(END - b, True, 15000, 3229, rules.AREA_OPEN_BAND, "", "") for b in (1, 2, 3)]
    open_low = [Tx(END - b, True, 2000, 1076, rules.AREA_OPEN_LOW, "", "") for b in (13, 14)]
    with_open = rules.rent_change(before_bounded + after_bounded + open_high + open_low, END)
    assert with_open.value == pytest.approx(0.1)
    assert (with_open.before, with_open.after, with_open.mix_changed) == (3, 3, False)

    # 4. Mixed bounded (<MIN_SAMPLE in one window) + open-bound must NOT fall back to monthly rent
    #    and invent a fake rent jump across incomparable sizes.
    mixed_thin = rules.rent_change(before_bounded + after_bounded[:2] + open_high, END)
    assert mixed_thin == rules.Change(None, 3, 2, False)

    # 5. All-open-bound private home (no PSF in either window) falls back cleanly to monthly rent.
    open_before = [
        Tx(END - b, True, 30000, 3229, rules.AREA_OPEN_BAND, "", "") for b in (12, 15, 19)
    ]
    open_after = [Tx(END - b, True, 33000, 3229, rules.AREA_OPEN_BAND, "", "") for b in (0, 3, 7)]
    open_move = rules.rent_change(open_before + open_after, END)
    assert open_move.value == pytest.approx(0.1)
    assert (open_move.before, open_move.after, open_move.mix_changed) == (3, 3, False)

    # 6. HDB rentals (no area) use monthly rent with mix_changed=False.
    hdb_before = [rent(b, amount=2500, area=None, kind="4 ROOM") for b in (12, 15, 18)]
    hdb_after = [rent(b, amount=2750, area=None, kind="4 ROOM") for b in (0, 3, 6)]
    hdb_move = rules.rent_change(hdb_before + hdb_after, END)
    assert hdb_move.value == pytest.approx(0.1)
    assert (hdb_move.before, hdb_move.after, hdb_move.mix_changed) == (3, 3, False)
    assert rules.rent_change(hdb_before[:2] + hdb_after, END) == rules.Change(None, 2, 3, False)


def test_home_rent_slices_bedrooms_buckets_windows_and_optional_omission(
    city: Path, manifest: dict[str, Any], index: dict[str, Any], tmp_path: Path
) -> None:
    assert "home_rent_slices" in manifest["products"]
    assert manifest["products"]["home_rent_slices"]["version"] == 1
    slices = read(city / manifest["products"]["home_rent_slices"]["path"])
    ids = home_ids(index)
    assert slices["version"] == 1
    for col in ("rchg", "rchg_n0", "rchg_n1", "rchg_mix"):
        assert len(slices["rent_change"][col]) == len(ids)

    # SKYLINE ONE has 5-bedroom >300 sqm rentals -> bucket "4+", rent=39000, rpsf=None, area=None.
    skyline_idx = ids.index("skyline-one")
    b4 = slices["bedrooms"]["4+"]
    pos = b4["i"].index(skyline_idx)
    assert (b4["rent"][pos], b4["rpsf"][pos], b4["n"][pos], b4["win"][pos], b4["area"][pos]) == (
        39000,
        None,
        3,
        12,
        None,
    )

    # No HDB homes and no bedroom-less landed rentals (SAMPLE GARDEN ESTATE) in bedrooms buckets.
    garden_idx = ids.index("sample-garden-estate")
    for table in slices["bedrooms"].values():
        assert garden_idx not in table["i"]
        assert all(index["homes"]["cls"][i] != rules.CLASS_HDB for i in table["i"])

    # Synthetic build covering: 12m rent_change (private rpsf + HDB rent), 12m vs 36m bedroom
    # window widening, 4+5 bedroom merge into "4+", empty bucket omission ("3"), landed noOfBedRoom,
    # mixed bedrooms, and full publish verification parity against shards.
    source = load_source(CITY)
    # Keep only 1 HDB, 1 condo, 1 landed, 1 mixed home so assertions are tight and explicit.
    keep_names = {
        "101 SAMPLE LOR 1",
        "MAPLE GARDENS",
        "SAMPLE GARDEN ESTATE",
        "MIXED CORNER ESTATE",
    }
    source.residential = [r for r in source.residential if r["canonical_name"] in keep_names]
    prop_by_name = {r["canonical_name"]: r["property_id"] for r in source.residential}
    tx_id = 1
    txs: list[dict[str, Any]] = []

    def add_tx(**kwargs: Any) -> None:
        nonlocal tx_id
        txs.append({"transaction_id": tx_id, **kwargs})
        tx_id += 1

    # HDB: 3 prior-year rentals ($2500) + 3 latest-year rentals ($2750) -> rchg = +0.1.
    for dt, amt in (
        ("2025-12-01", 2750),
        ("2025-09-01", 2750),
        ("2025-06-01", 2750),
        ("2024-12-01", 2500),
        ("2024-09-01", 2500),
        ("2024-06-01", 2500),
    ):
        add_tx(
            property_id=prop_by_name["101 SAMPLE LOR 1"],
            project="101 SAMPLE LOR 1",
            address=None,
            source="HDB Rental",
            contract_date=dt,
            district="TOA PAYOH",
            property_type="rent",
            price_sgd=None,
            rent_sgd=amt,
            size_sqft=None,
            floor_level=None,
            tenure=None,
            hdb_flat_type="4 ROOM",
        )

    # Condo (MAPLE GARDENS):
    # - 1-bed: 3 in latest 12m (12m win) + 3 in prior 12m -> gives private rpsf rchg AND bucket "1".
    # - 2-bed: 2 in latest 12m + 1 at 24m ago -> widens to 36m win (n=3) in bucket "2".
    # - 4-bed + 5-bed: 2x 4-bed + 1x 5-bed in latest 12m -> merges into bucket "4+" (win=12, n=3).
    # - Stale 3-bed at 40m ago -> must be excluded so bucket "3" is omitted!
    for dt, ptype, amt, sqft in (
        ("2026-06-01", "non-landed properties 1 bedroom", 3300, 1000.0),
        ("2026-03-01", "non-landed properties 1 bedroom", 3300, 1000.0),
        ("2025-10-01", "non-landed properties 1 bedroom", 3300, 1000.0),
        ("2025-06-01", "non-landed properties 1 bedroom", 3000, 1000.0),
        ("2025-03-01", "non-landed properties 1 bedroom", 3000, 1000.0),
        ("2024-10-01", "non-landed properties 1 bedroom", 3000, 1000.0),
        ("2026-05-01", "non-landed properties 2 bedroom", 4500, 900.0),
        ("2026-01-01", "non-landed properties 2 bedroom", 4500, 900.0),
        ("2024-06-01", "non-landed properties 2 bedroom", 4200, 900.0),
        ("2026-06-01", "non-landed properties 4 bedroom", 7000, 1400.0),
        ("2026-04-01", "non-landed properties 4 bedroom", 7200, 1400.0),
        ("2026-02-01", "non-landed properties 5 bedroom", 8000, 1600.0),
        ("2023-01-01", "non-landed properties 3 bedroom", 5500, 1100.0),
    ):
        add_tx(
            property_id=prop_by_name["MAPLE GARDENS"],
            project="MAPLE GARDENS",
            address="SAMPLE RISE 1",
            source="URA",
            contract_date=dt,
            district="20",
            property_type=ptype,
            price_sgd=None,
            rent_sgd=amt,
            size_sqft=sqft,
            floor_level=None,
            tenure=None,
        )

    # Landed (SAMPLE GARDEN ESTATE) carrying bedroom count via noOfBedRoom="4".
    add_tx(
        property_id=prop_by_name["SAMPLE GARDEN ESTATE"],
        project="SAMPLE GARDEN ESTATE",
        address=None,
        source="URA",
        contract_date="2026-05-01",
        district="20",
        property_type="terrace house",
        price_sgd=None,
        rent_sgd=11000,
        size_sqft=1883.68,
        floor_level=None,
        tenure=None,
        noOfBedRoom="4",
    )

    # Mixed (MIXED CORNER ESTATE) carrying bedroom count via bedrooms=2.
    add_tx(
        property_id=prop_by_name["MIXED CORNER ESTATE"],
        project="MIXED CORNER ESTATE",
        address=None,
        source="URA",
        contract_date="2026-04-01",
        district="20",
        property_type="semi-detached house",
        price_sgd=3600000,
        rent_sgd=None,
        size_sqft=1850.0,
        floor_level=None,
        tenure=None,
    )
    add_tx(
        property_id=prop_by_name["MIXED CORNER ESTATE"],
        project="MIXED CORNER ESTATE",
        address=None,
        source="URA",
        contract_date="2026-05-01",
        district="20",
        property_type="condo",
        price_sgd=None,
        rent_sgd=4600,
        size_sqft=914.93,
        floor_level=None,
        tenure=None,
        bedrooms=2,
    )

    source.transactions = txs
    syn_out = tmp_path / "synthetic-rent-slices"
    syn_manifest, _ = publish.publish(source, syn_out, as_of="2026-07-21")
    syn_index = read(syn_out / syn_manifest["products"]["home_index"]["path"])
    syn_ids = home_ids(syn_index)
    syn_slices = read(syn_out / syn_manifest["products"]["home_rent_slices"]["path"])

    assert set(syn_slices["bedrooms"]) == {"1", "2", "4+"}
    hdb_i = syn_ids.index("101-sample-lor-1")
    maple_i = syn_ids.index("maple-gardens")
    garden_i = syn_ids.index("sample-garden-estate")
    mixed_i = syn_ids.index("mixed-corner-estate")

    assert syn_slices["rent_change"]["rchg"][hdb_i] == 0.1
    assert syn_slices["rent_change"]["rchg_n0"][hdb_i] == 3
    assert syn_slices["rent_change"]["rchg_n1"][hdb_i] == 3
    assert syn_slices["rent_change"]["rchg_mix"][hdb_i] == 0
    assert syn_slices["rent_change"]["rchg"][maple_i] is not None

    assert syn_slices["bedrooms"]["1"]["i"] == [maple_i]
    assert syn_slices["bedrooms"]["1"]["win"] == [12]
    assert syn_slices["bedrooms"]["2"]["i"] == sorted([maple_i, mixed_i])
    maple_b2_pos = syn_slices["bedrooms"]["2"]["i"].index(maple_i)
    assert syn_slices["bedrooms"]["2"]["win"][maple_b2_pos] == 36
    assert syn_slices["bedrooms"]["2"]["n"][maple_b2_pos] == 3
    assert syn_slices["bedrooms"]["4+"]["i"] == sorted([maple_i, garden_i])
    maple_b4_pos = syn_slices["bedrooms"]["4+"]["i"].index(maple_i)
    assert syn_slices["bedrooms"]["4+"]["n"][maple_b4_pos] == 3
    assert syn_slices["bedrooms"]["4+"]["rent"][maple_b4_pos] == 7200

    # Optional omission when neither rent_change nor private bedroom slices exist (sales only).
    sales_only = load_source(CITY)
    sales_only.transactions = [t for t in sales_only.transactions if not t["rent_sgd"]]
    sales_manifest, _ = publish.publish(sales_only, tmp_path / "sales-only", as_of="2026-07-21")
    assert "home_rent_slices" not in sales_manifest["products"]
    assert not (
        tmp_path / "sales-only" / sales_manifest["revision"] / "home-rent-slices.json.gz"
    ).exists()


def test_verify_home_rent_slices_rejects_tamper(
    city: Path, manifest: dict[str, Any], index: dict[str, Any]
) -> None:
    root = city / manifest["revision"]
    base_files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.gz")}
    assert publish.verify_files(base_files) == []

    def check_tamper(mutate: Any) -> list[str]:
        files = dict(base_files)
        payload = publish.decode(files["home-rent-slices.json.gz"])
        mutate(payload)
        files["home-rent-slices.json.gz"] = publish.encode(payload)
        return publish.verify_files(files)

    assert any("malformed" in p for p in check_tamper(lambda d: d.__setitem__("version", 2)))
    assert any("malformed" in p for p in check_tamper(lambda d: d.__setitem__("version", True)))
    assert any(
        "rent_change.rchg has length" in p
        for p in check_tamper(lambda d: d["rent_change"]["rchg"].pop())
    )
    assert any(
        "rent_change.rchg_n0[0] is invalid" in p
        for p in check_tamper(lambda d: d["rent_change"]["rchg_n0"].__setitem__(0, True))
    )
    assert any(
        "rent_change.rchg_mix[0] is invalid" in p
        for p in check_tamper(lambda d: d["rent_change"]["rchg_mix"].__setitem__(0, False))
    )
    assert any(
        "rent_change.rchg[0] is invalid" in p
        for p in check_tamper(lambda d: d["rent_change"]["rchg"].__setitem__(0, True))
    )
    assert any(
        "transactions give" in p
        for p in check_tamper(
            lambda d: d["rent_change"]["rchg_n1"].__setitem__(
                0, d["rent_change"]["rchg_n1"][0] + 1
            )
        )
    )
    assert any(
        "invalid bucket '5'" in p
        for p in check_tamper(lambda d: d["bedrooms"].__setitem__("5", d["bedrooms"]["4+"]))
    )
    assert any(
        "missing or empty" in p
        for p in check_tamper(
            lambda d: d["bedrooms"].__setitem__(
                "1", {"i": [], "rent": [], "rpsf": [], "n": [], "win": [], "area": []}
            )
        )
    )
    assert any(
        "bedrooms[1].n[0] is invalid" in p
        for p in check_tamper(lambda d: d["bedrooms"]["1"]["n"].__setitem__(0, True))
    )
    assert any(
        "bedrooms[1].i contains invalid index" in p
        for p in check_tamper(lambda d: d["bedrooms"]["1"]["i"].__setitem__(0, True))
    )
    hdb_idx = next(
        i for i, cls in enumerate(index["homes"]["cls"]) if cls == rules.CLASS_HDB
    )
    assert any(
        "includes HDB home" in p
        for p in check_tamper(lambda d: d["bedrooms"]["1"]["i"].__setitem__(0, hdb_idx))
    )
    assert any(
        "transactions give" in p
        for p in check_tamper(
            lambda d: d["bedrooms"]["1"]["rent"].__setitem__(
                0, d["bedrooms"]["1"]["rent"][0] + 50
            )
        )
    )
    assert any(
        "bedrooms[1] is missing" in p
        for p in check_tamper(
            lambda d: [d["bedrooms"]["1"][col].pop() for col in d["bedrooms"]["1"]]
        )
    )


def test_build_diagnostics_and_cli_atomic_output(
    city: Path, manifest: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. CLI --diagnostics writes formatted JSON atomically without altering manifest or index.
    out_with_diag = tmp_path / "out-with-diag"
    diag_path = tmp_path / "reports" / "nested" / "build-diagnostics.json"
    assert run([*CITY_ARGS, "--out", str(out_with_diag), "--diagnostics", str(diag_path)]) == 0
    assert diag_path.is_file()
    assert not diag_path.with_name(f"{diag_path.name}.partial").exists()
    assert (out_with_diag / "manifest.json").read_bytes() == (city / "manifest.json").read_bytes()
    assert (
        out_with_diag / manifest["products"]["home_index"]["path"]
    ).read_bytes() == (city / manifest["products"]["home_index"]["path"]).read_bytes()

    diag = json.loads(diag_path.read_text(encoding="utf-8"))
    assert diag["revision"] == manifest["revision"]
    assert diag["as_of"] == manifest["as_of"]
    assert diag["homes_total"] == manifest["counts"]["homes"]
    assert sum(diag["homes_by_class"].values()) == diag["homes_total"]
    assert diag["homes_by_class"] == {"hdb": 37, "condo": 19, "landed": 2, "mixed": 1}

    loc = diag["locations"]
    assert (loc["verified"], loc["unverified"], loc["failed"]) == (51, 5, 3)
    assert loc["verified_pct"] == round(100.0 * 51 / 59, 2)

    fp = diag["footprints"]
    assert fp["exact"] + fp["same_site"] + fp["nearby"] + fp["none"] == diag["homes_total"]
    assert fp["matched_pct"] == round(
        100.0 * (fp["exact"] + fp["same_site"] + fp["nearby"]) / diag["homes_total"], 2
    )

    tx = diag["transactions"]
    assert tx["linked"] + tx["unlinked"] == manifest["counts"]["tx_total"]
    assert tx["unlinked"] == 5
    assert tx["unlinked_pct"] == round(100.0 * 5 / manifest["counts"]["tx_total"], 2)
    assert tx["top_unlinked_projects"] == [
        {"project": "LANDED HOUSING DEVELOPMENT", "count": 3},
        {"project": "FUTURE RESIDENCES", "count": 2},
    ]

    assert diag["products"] == {
        "primary_schools_count": 2,
        "nearby_amenities_by_kind": {"hawker": 1, "mall": 1, "park": 1, "supermarket": 1},
        "rent_change_homes": 0,
        "bedroom_slice_rows_by_bucket": {"1": 3, "2": 9, "3": 2, "4+": 3},
    }

    # 2. top_unlinked_projects is capped at top 15 sorted by (-count, project).
    source = load_source(CITY)
    next_tx = max(t["transaction_id"] for t in source.transactions) + 1
    for rank in range(18):
        project_name = f"UNLINKED PROJECT {rank:02d}"
        for _ in range(rank + 1):
            source.transactions.append(
                {
                    "transaction_id": next_tx,
                    "property_id": 80_000 + rank,
                    "project": project_name,
                    "address": None,
                    "source": "URA",
                    "contract_date": "2026-06-01",
                    "district": "12",
                    "property_type": "condo",
                    "price_sgd": 1_500_000,
                    "rent_sgd": None,
                    "size_sqft": 800.0,
                    "floor_level": None,
                    "tenure": None,
                }
            )
            next_tx += 1
    built = products.build(source)
    capped_diag = publish.build_diagnostics(built, revision="rev-cap", as_of="2026-07-21")
    top = capped_diag["transactions"]["top_unlinked_projects"]
    assert len(top) == 15
    assert top[0] == {"project": "UNLINKED PROJECT 17", "count": 18}
    assert top[-1] == {"project": "UNLINKED PROJECT 03", "count": 4}

    # 3. Failed verification must never write or overwrite the diagnostics file.
    fail_diag = tmp_path / "failed-diag.json"
    monkeypatch.setattr(publish, "SHARD_LIMIT", 10)
    assert (
        run([*CITY_ARGS, "--out", str(tmp_path / "fail-out"), "--diagnostics", str(fail_diag)])
        == 1
    )
    assert not fail_diag.exists()


def test_rent_change_monthly_fallback_flags_composition_mix() -> None:
    # (a) Uniform 4 ROOM HDB block -> mix_changed is False (rchg_mix == 0).
    hdb_4_before = [rent(b, amount=2800, area=None, kind="4 ROOM") for b in (12, 15, 18)]
    hdb_4_after = [rent(b, amount=3080, area=None, kind="4 ROOM") for b in (0, 3, 6)]
    uniform_hdb = rules.rent_change(hdb_4_before + hdb_4_after, END)
    assert uniform_hdb.value == pytest.approx(0.1)
    assert uniform_hdb.mix_changed is False

    # (b) 3 ROOM -> 5 ROOM HDB shift -> mix_changed is True (rchg_mix == 1).
    hdb_3_before = [rent(b, amount=2400, area=None, kind="3 ROOM") for b in (12, 15, 18)]
    hdb_5_after = [rent(b, amount=3600, area=None, kind="5 ROOM") for b in (0, 3, 6)]
    shifted_hdb = rules.rent_change(hdb_3_before + hdb_5_after, END)
    assert shifted_hdb.value == pytest.approx(0.5)
    assert shifted_hdb.mix_changed is True

    # Mixed flat types in both windows and unknown HDB flat type also flag mix_changed.
    hdb_3_after = [rent(0, amount=2600, area=None, kind="3 ROOM")]
    mixed_both = rules.rent_change(
        hdb_3_before[:2] + hdb_4_before[:1] + hdb_3_after + hdb_4_after[:2], END
    )
    assert mixed_both.value is not None
    assert mixed_both.mix_changed is True
    unknown_before = [rent(b, amount=2500, area=None, kind="") for b in (12, 15, 18)]
    unknown_after = [rent(b, amount=2750, area=None, kind="") for b in (0, 3, 6)]
    assert rules.rent_change(unknown_before + unknown_after, END).mix_changed is True

    # (c) AREA_OPEN_LOW -> AREA_OPEN_BAND private shift -> mix_changed is True (rchg_mix == 1).
    open_low_before = [
        Tx(END - b, True, 2000, 1076, rules.AREA_OPEN_LOW, "", "") for b in (12, 15, 18)
    ]
    open_high_after = [
        Tx(END - b, True, 20000, 3229, rules.AREA_OPEN_BAND, "", "") for b in (0, 3, 6)
    ]
    shifted_open = rules.rent_change(open_low_before + open_high_after, END)
    assert shifted_open.value == pytest.approx(9.0)
    assert shifted_open.mix_changed is True


def test_rent_slices_handles_zero_rpsf_and_excludes_non_positive_rents(tmp_path: Path) -> None:
    # Zero/negative bounded rentals must NOT count toward MIN_SAMPLE in rent_change().
    before_pos = [rent(b, amount=3000, area=1000) for b in (12, 15, 18)]
    after_pos = [rent(b, amount=3300, area=1000) for b in (0, 3)]
    zero_tx = Tx(END - 5, True, 0, 1000, rules.AREA_BAND, "", "")
    neg_tx = Tx(END - 6, True, -500, 1000, rules.AREA_BAND, "", "")
    assert rules.rent_change(before_pos + after_pos + [zero_tx, neg_tx], END) == rules.Change(
        None, 3, 2, False
    )

    # Low-rent / large-area private rental rounding to rpsf == 0.00 publishes and verifies cleanly,
    # and negative rentals are excluded from bedroom slices in both builder and verifier.
    source = load_source(CITY)
    condo = next(r for r in source.residential if r["canonical_name"] == "MAPLE GARDENS")
    source.residential = [condo]
    source.transactions = [
        {
            "transaction_id": 1,
            "property_id": condo["property_id"],
            "project": condo["canonical_name"],
            "address": "SAMPLE RISE 1",
            "source": "URA",
            "contract_date": "2026-06-01",
            "district": "20",
            "property_type": "non-landed properties 1 bedroom",
            "price_sgd": None,
            "rent_sgd": 10.0,
            "size_sqft": 2500.0,
            "floor_level": None,
            "tenure": None,
        },
        {
            "transaction_id": 2,
            "property_id": condo["property_id"],
            "project": condo["canonical_name"],
            "address": "SAMPLE RISE 1",
            "source": "URA",
            "contract_date": "2026-05-01",
            "district": "20",
            "property_type": "non-landed properties 2 bedroom",
            "price_sgd": None,
            "rent_sgd": -500.0,
            "size_sqft": 900.0,
            "floor_level": None,
            "tenure": None,
        },
    ]
    out = tmp_path / "zero-rpsf"
    manifest, _ = publish.publish(source, out, as_of="2026-07-21")
    slices = read(out / manifest["products"]["home_rent_slices"]["path"])
    assert list(slices["bedrooms"]) == ["1"]
    assert slices["bedrooms"]["1"]["rent"] == [10]
    assert slices["bedrooms"]["1"]["rpsf"] == [0.0]

    # Negative rpsf in a tampered payload is still rejected.
    root = out / manifest["revision"]
    files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.gz")}
    tampered = publish.decode(files["home-rent-slices.json.gz"])
    tampered["bedrooms"]["1"]["rpsf"][0] = -0.01
    files["home-rent-slices.json.gz"] = publish.encode(tampered)
    assert any("bedrooms[1].rpsf[0] is invalid" in p for p in publish.verify_files(files))


@pytest.mark.parametrize(
    ("property_type", "extra", "expected_unit", "expected_bucket"),
    [
        ("condo", {"bedrooms": "²"}, "", None),
        ("non-landed properties ² bedroom", {}, "Non-landed properties ² bedroom", None),
        ("condo", {"bedrooms": "", "noOfBedRoom": "2"}, "2-bedroom", "2"),
        ("condo", {"bedrooms": "   ", "noOfBedRoom": "2"}, "2-bedroom", "2"),
        ("condo", {"bedrooms": 2.0}, "2-bedroom", "2"),
        ("condo", {"bedrooms": 2.5}, "", None),
        ("condo", {"bedrooms": float("inf")}, "", None),
        ("condo", {"bedrooms": True}, "", None),
        ("condo", {"bedrooms": "4+"}, "4+-bedroom", "4+"),
        ("condo", {"bedrooms": "3+"}, "3+-bedroom", None),
        ("condo", {"bedrooms": "2 Bedroom"}, "2-bedroom", "2"),
        ("condo", {"bedrooms": "2-Bedroom"}, "2-bedroom", "2"),
        ("Condo 2-bedroom", {}, "2-bedroom", "2"),
        ("non-landed properties 4+ bedroom", {}, "4+-bedroom", "4+"),
        ("non-landed properties 3+ bedroom", {}, "3+-bedroom", None),
    ],
)
def test_private_bedroom_parsing_handles_unicode_digits_and_variants(
    property_type: str,
    extra: dict[str, Any],
    expected_unit: str,
    expected_bucket: str | None,
) -> None:
    row: dict[str, Any] = {
        "source": "URA",
        "contract_date": "2026-06-01",
        "property_type": property_type,
        "price_sgd": None,
        "rent_sgd": 4000,
        "size_sqft": 900.0,
        "floor_level": None,
        **extra,
    }
    tx = products.to_tx(row)
    assert tx.unit_type == expected_unit
    assert rules.bedroom_bucket(tx.unit_type) == expected_bucket


def test_home_signals_excludes_retired_school_quality_and_keeps_objective_school() -> None:
    assert "school_quality" not in products.SIGNAL_NAMES
    assert "school_quality" in products.EXCLUDED_SIGNALS

    source = load_source(CITY)
    source.signals["dimensions"] = [*source.signals["dimensions"], "school", "school_quality"]
    source.signals["dimension_metadata"] = [
        *source.signals["dimension_metadata"],
        {
            "code": "school",
            "display_name": "Schools",
            "tooltip": "Proximity to MOE schools.",
            "hidden_by_default": False,
        },
        {
            "code": "school_quality",
            "display_name": "Top Pri Schs",
            "tooltip": "Retired snapshot entry that must be dropped even if present.",
            "hidden_by_default": True,
        },
    ]
    for item in source.signals["items"]:
        item["signals"]["school"] = 0.72
        item["signals"]["school_quality"] = 0.99

    built = products.build(source)
    dim_codes = [d["code"] for d in built.products["home_signals"]["dims"]]
    assert "school" in dim_codes
    assert "school_quality" not in dim_codes
    assert len(built.products["home_signals"]["scores"]) == len(dim_codes)


def test_unit_transactions_csr_windows_area_bands_flat_types_and_index_parity(
    city: Path, manifest: dict[str, Any], tmp_path: Path
) -> None:
    assert "home_unit_sale" in manifest["products"]
    assert "home_unit_rent" in manifest["products"]
    assert manifest["products"]["home_unit_sale"]["version"] == 1
    assert manifest["products"]["home_unit_rent"]["version"] == 1

    index = read(city / manifest["products"]["home_index"]["path"])
    homes = index["homes"]
    home_count = len(homes["name"])
    unit_sale = read(city / manifest["products"]["home_unit_sale"]["path"])
    unit_rent = read(city / manifest["products"]["home_unit_rent"]["path"])

    for payload in (unit_sale, unit_rent):
        assert payload["version"] == 1
        assert payload["homes"] == home_count
        assert payload["types"][0] == ""
        assert payload["types"][1:] == sorted(set(payload["types"][1:]))
        off = payload["off"]
        assert len(off) == home_count + 1
        assert off[0] == 0
        assert all(off[i] <= off[i + 1] for i in range(home_count))
        total = off[-1]
        assert total > 0
        for col in ("w", "z", "b", "a", "ti"):
            assert len(payload[col]) == total

    # Parity: recomputing unfiltered medians directly from the CSR tables must match home_index
    # for every single home in the synthetic city.
    for is_rent, payload in ((False, unit_sale), (True, unit_rent)):
        off = payload["off"]
        for i in range(home_count):
            rows = [
                (payload["w"][k], payload["z"][k], payload["b"][k], payload["a"][k])
                for k in range(off[i], off[i + 1])
            ]
            m12 = [r for r in rows if r[0] == 1]
            chosen = m12 if len(m12) >= rules.MIN_SAMPLE else rows
            win = rules.SHORT_WINDOW if len(m12) >= rules.MIN_SAMPLE else (
                rules.LONG_WINDOW if chosen else 0
            )
            amts = [r[3] for r in chosen]
            sized = [r[1] for r in chosen if r[1] > 0 and r[2] < 2]
            rated = [r[3] / r[1] for r in chosen if r[1] > 0 and r[2] < 2]
            enough_psf = len(rated) >= rules.MIN_SAMPLE or len(rated) == len(chosen)
            enough_area = len(sized) >= rules.MIN_SAMPLE or len(sized) == len(chosen)
            exp_amt = rules.half_up(rules.median_of(amts))
            exp_area = rules.half_up(rules.median_of(sized)) if enough_area else None
            if is_rent:
                exp_rpsf = rules.half_up(rules.median_of(rated), 2) if enough_psf else None
                assert homes["rent"][i] == exp_amt
                assert homes["rent_psf"][i] == exp_rpsf
                assert homes["rent_area"][i] == exp_area
                assert homes["rent_n"][i] == len(chosen)
                assert homes["rent_w"][i] == win
            else:
                exp_psf = rules.half_up(rules.median_of(rated)) if enough_psf else None
                assert homes["price"][i] == exp_amt
                assert homes["psf"][i] == exp_psf
                assert homes["sale_area"][i] == exp_area
                assert homes["sale_n"][i] == len(chosen)
                assert homes["sale_w"][i] == win

    # Synthetic multi-unit condo (V on Shenton pattern) + HDB block + area bands + 12m/36m/40m.
    source = load_source(CITY)
    condo = next(r for r in source.residential if r["canonical_name"] == "MAPLE GARDENS")
    hdb = next(r for r in source.residential if r["canonical_name"] == "101 SAMPLE LOR 1")
    source.residential = [hdb, condo]
    source.transactions = [
        # Condo rentals: 12m exact/band, 12m open-high (>300 sqm), 12m open-low (<=100 sqm),
        # 24m (13..36m -> w=0), and 40m (outside 36m -> excluded).
        {
            "transaction_id": 1,
            "property_id": condo["property_id"],
            "project": condo["canonical_name"],
            "address": "SAMPLE RISE 1",
            "source": "URA",
            "contract_date": "2026-06-01",
            "district": "20",
            "property_type": "non-landed properties 1 bedroom",
            "price_sgd": None,
            "rent_sgd": 4350.0,
            "size_sqft": 700.0,
            "floor_level": None,
            "tenure": None,
        },
        {
            "transaction_id": 2,
            "property_id": condo["property_id"],
            "project": condo["canonical_name"],
            "address": "SAMPLE RISE 1",
            "source": "URA",
            "contract_date": "2026-05-01",
            "district": "20",
            "property_type": "non-landed properties 4 bedroom",
            "price_sgd": None,
            "rent_sgd": 18000.0,
            "size_sqft": round(300 * rules.SQFT_PER_SQM, 2),
            "floor_level": None,
            "tenure": None,
        },
        {
            "transaction_id": 3,
            "property_id": condo["property_id"],
            "project": condo["canonical_name"],
            "address": "SAMPLE RISE 1",
            "source": "URA",
            "contract_date": "2026-04-01",
            "district": "20",
            "property_type": "non-landed properties 2 bedroom",
            "price_sgd": None,
            "rent_sgd": 5000.0,
            "size_sqft": round(100 * rules.SQFT_PER_SQM, 2),
            "floor_level": None,
            "tenure": None,
        },
        {
            "transaction_id": 4,
            "property_id": condo["property_id"],
            "project": condo["canonical_name"],
            "address": "SAMPLE RISE 1",
            "source": "URA",
            "contract_date": "2024-08-01",
            "district": "20",
            "property_type": "non-landed properties 1 bedroom",
            "price_sgd": None,
            "rent_sgd": 4100.0,
            "size_sqft": 700.0,
            "floor_level": None,
            "tenure": None,
        },
        {
            "transaction_id": 5,
            "property_id": condo["property_id"],
            "project": condo["canonical_name"],
            "address": "SAMPLE RISE 1",
            "source": "URA",
            "contract_date": "2023-01-01",  # > 36m old -> must be excluded
            "district": "20",
            "property_type": "non-landed properties 1 bedroom",
            "price_sgd": None,
            "rent_sgd": 3200.0,
            "size_sqft": 700.0,
            "floor_level": None,
            "tenure": None,
        },
        # HDB sales: 4 ROOM in 12m (w=1) and 5 ROOM in 20m (w=0)
        {
            "transaction_id": 6,
            "property_id": hdb["property_id"],
            "project": hdb["canonical_name"],
            "address": None,
            "source": "HDB Resale",
            "contract_date": "2026-06-01",
            "district": "TOA PAYOH",
            "property_type": "buy",
            "hdb_flat_type": "4 ROOM",
            "price_sgd": 600000.0,
            "rent_sgd": None,
            "size_sqft": 990.0,
            "floor_level": "04 TO 06",
            "tenure": None,
        },
        {
            "transaction_id": 7,
            "property_id": hdb["property_id"],
            "project": hdb["canonical_name"],
            "address": None,
            "source": "HDB Resale",
            "contract_date": "2024-10-01",
            "district": "TOA PAYOH",
            "property_type": "buy",
            "hdb_flat_type": "5 ROOM",
            "price_sgd": 780000.0,
            "rent_sgd": None,
            "size_sqft": 1200.0,
            "floor_level": "10 TO 12",
            "tenure": None,
        },
        # HDB rental: no floor area (z=0), 4 ROOM flat type
        {
            "transaction_id": 8,
            "property_id": hdb["property_id"],
            "project": hdb["canonical_name"],
            "address": None,
            "source": "HDB Rental",
            "contract_date": "2025-12-01",
            "district": "TOA PAYOH",
            "property_type": "rent",
            "hdb_flat_type": "4 ROOM",
            "price_sgd": None,
            "rent_sgd": 3200.0,
            "size_sqft": None,
            "floor_level": None,
            "tenure": None,
        },
    ]
    out = tmp_path / "unit-custom"
    custom_manifest, _ = publish.publish(source, out, as_of="2026-07-21")
    u_sale = read(out / custom_manifest["products"]["home_unit_sale"]["path"])
    u_rent = read(out / custom_manifest["products"]["home_unit_rent"]["path"])

    # Homes are sorted by id: 101-sample-lor-1 (index 0), maple-gardens (index 1).
    assert u_sale["types"] == ["", "4 ROOM", "5 ROOM"]
    assert u_sale["off"] == [0, 2, 2]
    assert u_sale["w"] == [1, 0]
    assert u_sale["z"] == [990, 1200]
    assert u_sale["b"] == [0, 0]
    assert u_sale["a"] == [600000, 780000]
    assert u_sale["ti"] == [1, 2]

    assert u_rent["types"] == ["", "4 ROOM"]
    assert u_rent["off"] == [0, 1, 5]  # 1 HDB rental + 4 in-36m condo rentals (40m tx dropped)
    assert u_rent["z"][0] == 0
    assert u_rent["ti"][0] == 1
    assert u_rent["w"][1:] == [1, 1, 1, 0]
    assert u_rent["b"][1:] == [
        rules.AREA_BAND,
        rules.AREA_OPEN_BAND,
        rules.AREA_OPEN_LOW,
        rules.AREA_BAND,
    ]
    assert u_rent["a"][1:] == [4350, 18000, 5000, 4100]
    assert u_rent["ti"][1:] == [0, 0, 0, 0]

    # Optionality: a sale-only source omits home_unit_rent cleanly.
    source.transactions = [t for t in source.transactions if t["rent_sgd"] is None]
    sale_only_out = tmp_path / "sale-only"
    sale_only_manifest, _ = publish.publish(source, sale_only_out, as_of="2026-07-21")
    assert "home_unit_sale" in sale_only_manifest["products"]
    assert "home_unit_rent" not in sale_only_manifest["products"]


def test_verify_unit_transactions_rejects_malformed_and_tampered_payloads(
    city: Path, manifest: dict[str, Any], tmp_path: Path
) -> None:
    root = city / manifest["revision"]
    base_files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.gz")}
    assert publish.verify_files(base_files) == []

    def check_tamper(file_name: str, mutate: Any) -> list[str]:
        files = dict(base_files)
        payload = publish.decode(files[file_name])
        mutate(payload)
        files[file_name] = publish.encode(payload)
        return publish.verify_files(files)

    for fname, pname in (
        ("home-unit-sale.json.gz", "home_unit_sale"),
        ("home-unit-rent.json.gz", "home_unit_rent"),
    ):
        assert any(
            f"{pname} payload is malformed" in p
            for p in check_tamper(fname, lambda d: d.__setitem__("version", 2))
        )
        assert any(
            f"{pname} payload is malformed" in p
            for p in check_tamper(fname, lambda d: d.__setitem__("homes", d["homes"] - 1))
        )
        assert any(
            f"{pname} payload is malformed" in p
            for p in check_tamper(fname, lambda d: d["off"].pop())
        )
        assert any(
            f"{pname}.off must start at 0 and be non-decreasing" in p
            for p in check_tamper(fname, lambda d: d["off"].__setitem__(0, 1))
        )
        assert any(
            f"{pname}.off must start at 0 and be non-decreasing" in p
            for p in check_tamper(
                fname,
                lambda d: d["off"].__setitem__(1, d["off"][-1] + 5),
            )
        )
        assert any(
            f"{pname} must be omitted when empty" in p
            for p in check_tamper(
                fname,
                lambda d: d.update(
                    {"off": [0] * (d["homes"] + 1), "w": [], "z": [], "b": [], "a": [], "ti": []}
                ),
            )
        )
        assert any(
            f"{pname}.a has length" in p
            for p in check_tamper(fname, lambda d: d["a"].pop())
        )
        assert any(
            f"{pname}.w[0] is invalid" in p
            for p in check_tamper(fname, lambda d: d["w"].__setitem__(0, 2))
        )
        assert any(
            f"{pname}.b[0] is invalid" in p
            for p in check_tamper(fname, lambda d: d["b"].__setitem__(0, 4))
        )
        assert any(
            f"{pname}.z[0] is invalid" in p
            for p in check_tamper(fname, lambda d: d["z"].__setitem__(0, -1))
        )
        assert any(
            f"{pname}.ti[0] is out of bounds" in p
            for p in check_tamper(fname, lambda d: d["ti"].__setitem__(0, len(d["types"])))
        )
        assert any(
            f"{pname} " in p and "disagrees with published transactions" in p
            for p in check_tamper(fname, lambda d: d["a"].__setitem__(0, d["a"][0] + 100))
        )

    # Full check_site (map-site-check) passes when valid and flags unregistered unit files.
    site = tmp_path / "site-unit-check"
    homes_dir = site / "homes"
    (site / "index.html").parent.mkdir(parents=True)
    (site / "index.html").write_text('<script src="/assets/index.js"></script>')
    src = load_source(CITY)
    site_manifest, _ = publish.publish(src, homes_dir, as_of="2026-07-21")
    assert "home_unit_sale" in site_manifest["products"]
    assert "home_unit_rent" in site_manifest["products"]

    # Check unregistered unit product is caught by check_site.
    unreg = json.loads((homes_dir / "manifest.json").read_text())
    unreg["products"].pop("home_unit_rent")
    (homes_dir / "manifest.json").write_text(json.dumps(unreg))
    problems = publish.check_site(site, "/")
    assert any(
        "home-unit-rent.json.gz is present but home_unit_rent is not registered" in p
        for p in problems
    )

