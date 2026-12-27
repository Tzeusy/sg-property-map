"""Matches homes to buildings, conservatively: inside one, or within 15 metres.

A project's price covers all its blocks, so a private project also takes the other buildings
of its site, when the map names that site after it and no other home stands there.
`KNOWN_BLOCKS` lists the few added by hand.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Hashable, Iterator, Mapping
from itertools import pairwise
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING, Any

from main.home_products.buildings import BLOCK_MIN_M2, NEAR_LIMIT_M
from main.home_products.naming import project_words
from main.home_products.rules import (
    CLASS_CONDO,
    CLASS_HDB,
    CLASS_LANDED,
    CLASS_MIXED,
    LOCATION_FAILED,
    LOCATION_OK,
)

if TYPE_CHECKING:
    from main.home_products.buildings import Buildings
    from main.home_products.products import Home

ASSUMED_HEIGHT_M = {CLASS_LANDED: 9}
DEFAULT_HEIGHT_M = 36
INSIDE, NEARBY, SAME_SITE = 0, 1, 2
# Safety bounds for matching a sole condo/mixed project onto an unnamed residential site.
UNNAMED_SITE_MAX_M2 = 80_000.0
UNNAMED_SITE_MAX_BLOCKS = 16
# Blocks of projects whose site the map leaves unnamed: a point inside each further block.
KNOWN_BLOCKS = {"Marina One Residences": [(1.276567, 103.8532)]}
_GENERIC = {"THE", "CONDOMINIUM", "CONDO", "APARTMENT", "APARTMENTS"}


def choose_matches(
    candidates: list[tuple[int, Hashable, float]], limit_m: float = NEAR_LIMIT_M
) -> dict[int, bool]:
    """One home per building: home -> is_inside, from (home, building, metres)."""
    best: dict[Hashable, tuple[float, int]] = {}
    for home, building, metres in candidates:
        if metres <= limit_m and (metres, home) < best.get(building, (math.inf, 0)):
            best[building] = (metres, home)
    return {home: metres == 0 for metres, home in best.values()}


def read_header(basemap: Path) -> dict[str, Any]:
    from pmtiles.reader import MmapSource, Reader

    with basemap.open("rb") as f:
        return Reader(MmapSource(f)).header()


def _same_name(a: str, b: str) -> bool:
    one, two = ("".join(w for w in project_words(n) if w not in _GENERIC) for n in (a, b))
    return one == two != ""


def _site_names(buildings: Buildings, *, site_only: bool = False) -> defaultdict[int, list[str]]:
    names: defaultdict[int, list[str]] = defaultdict(list)
    entries = buildings.site_names_only if site_only else buildings.names
    for name, point in entries:
        if (site := buildings.site_at(point)) is not None:
            names[site].append(name)
    return names


def name_estates(homes: list[Home], buildings: Buildings) -> int:
    """Gives HDB blocks the name of their estate, such as Pinnacle@Duxton; returns how many.

    Transactions only know a block by number and street. A site with several names is skipped.
    """
    from main.home_products.buildings import place

    names, named = _site_names(buildings, site_only=True), 0
    for h in homes:
        if h.cls != CLASS_HDB or h.loc != LOCATION_OK:
            continue
        site = buildings.site_at(place(h.lat, h.lon))
        if site is not None and len(found := set(names.get(site, ()))) == 1:
            h.alt = found.pop()
            named += 1
    return named


def find_sites(
    homes: list[Home],
    buildings: Buildings,
    *,
    claimed: Mapping[Hashable, int] | None = None,
) -> dict[int, int]:
    """home -> the site that is its own: named after it, or a bounded unnamed condo site
    with no other home on it and no blocks already claimed by another home.
    """
    from main.home_products.buildings import place

    names = _site_names(buildings)
    on_ok: defaultdict[int, list[int]] = defaultdict(list)
    on_placed: defaultdict[int, list[int]] = defaultdict(list)
    for i, h in enumerate(homes):
        if h.loc == LOCATION_FAILED:
            continue
        site = buildings.site_at(place(h.lat, h.lon))
        if site is None:
            continue
        on_placed[site].append(i)
        if h.loc == LOCATION_OK:
            on_ok[site].append(i)
    matched: dict[int, int] = {}
    for site, ids in on_ok.items():
        if len(ids) != 1:
            continue
        i = ids[0]
        if homes[i].cls not in (CLASS_CONDO, CLASS_MIXED):
            continue
        site_names = names[site]
        if site_names:
            if any(_same_name(homes[i].name, name) for name in site_names):
                matched[i] = site
        else:
            if len(on_placed[site]) != 1:
                continue
            polygon = buildings.sites[site]
            if polygon.area > UNNAMED_SITE_MAX_M2:
                continue
            site_blocks = [
                k
                for k in buildings.standing_on(polygon)
                if not buildings.parts[k] and buildings.shapes[k].area >= BLOCK_MIN_M2
            ]
            if not (1 <= len(site_blocks) <= UNNAMED_SITE_MAX_BLOCKS):
                continue
            if claimed is not None and any(
                (owner := claimed.get(buildings.keys[k])) is not None and owner != i
                for k in site_blocks
            ):
                continue
            matched[i] = site
    return matched


def pack(ring: list[list[float]]) -> list[int]:
    """Millionths of a degree, longitude first: the first corner, then each step to the next.

    The last corner repeats the first, so it is left out. Steps compress to half the size.
    """
    corners = [(round(x * 1e6), round(y * 1e6)) for x, y in ring[:-1]]
    steps = [(x - u, y - v) for (u, v), (x, y) in pairwise([(0, 0), *corners])]
    return [n for step in steps for n in step]


def build_footprints(
    homes: list[Home], buildings: Buildings
) -> tuple[dict[str, Any], dict[str, int]]:
    outline: dict[int, int] = {}
    candidates: list[tuple[int, Hashable, float]] = []
    for i, h in enumerate(homes):
        found = buildings.nearest(h.lat, h.lon) if h.loc == LOCATION_OK else None
        if found:
            outline[i] = found[0]
            candidates.append((i, buildings.keys[found[0]], found[1]))
    matches = choose_matches(candidates)
    # Every home's own building is settled before any site adds more.
    claimed = {buildings.keys[outline[i]]: i for i in matches}
    drawn: dict[int, dict[int, int]] = {}
    for i, inside in sorted(matches.items()):
        drawn[i] = {outline[i]: INSIDE if inside else NEARBY}
    blocks = 0
    for i, site in sorted(find_sites(homes, buildings, claimed=claimed).items()):
        for k in buildings.standing_on(buildings.sites[site]):
            if buildings.parts[k] or buildings.shapes[k].area < BLOCK_MIN_M2:
                continue
            if claimed.setdefault(buildings.keys[k], i) == i and k not in drawn.get(i, {}):
                own = drawn.setdefault(i, {})
                had_any = bool(own)
                own[k] = SAME_SITE
                if had_any:
                    blocks += 1
    for i, h in enumerate(homes):
        if h.loc != LOCATION_OK:
            continue
        for lat, lon in KNOWN_BLOCKS.get(h.name, ()):
            found = buildings.nearest(lat, lon)
            if found and found[1] == 0 and claimed.setdefault(buildings.keys[found[0]], i) == i:
                own = drawn.setdefault(i, {})
                if found[0] not in own:
                    had_any = bool(own)
                    own[found[0]] = SAME_SITE
                    if had_any:
                        blocks += 1
    # Traverse tower -> containing podium first so sibling towers on that podium are picked up next.
    for i, own in sorted(drawn.items()):
        for k, match in list(own.items()):
            for podium in buildings.podiums_under(k):
                if claimed.setdefault(buildings.keys[podium], i) == i:
                    own.setdefault(podium, match)
    # Whatever stands on a home's building is its too: the towers above a podium.
    for i, own in sorted(drawn.items()):
        for k, match in list(own.items()):
            for upper in buildings.standing_on(buildings.shapes[k]):
                if claimed.setdefault(buildings.keys[upper], i) == i:
                    own.setdefault(upper, match)
    shapes = [
        shape
        for i, own in sorted(drawn.items())
        for shape in _shapes(i, homes[i].cls, own, buildings)
    ]
    quality = Counter(min(own.values()) for own in drawn.values())
    return {"version": 2, "shapes": shapes}, {
        "footprints_inside": quality[INSIDE],
        "footprints_near": quality[NEARBY],
        "footprints_site": quality[SAME_SITE],
        "footprints_none": len(homes) - len(drawn),
        "footprints_more_blocks": blocks,
    }


def _shapes(
    i: int, cls: int, own: dict[int, int], buildings: Buildings
) -> Iterator[dict[str, Any]]:
    known = [h for k in own if not buildings.parts[k] and (h := buildings.heights[k])]
    assumed = ASSUMED_HEIGHT_M.get(cls) or (median(known) if known else DEFAULT_HEIGHT_M)
    for k, match in sorted(own.items()):
        height = buildings.heights[k]
        floor = round(buildings.floors[k])
        shape = {
            "i": i,
            "b": buildings.keys[k],
            "h": max(round(height or assumed), floor + 1),
            "q": match,
            "r": pack(buildings.ring(k)),
        }
        if floor:
            shape["f"] = floor
        if not height:
            shape["ha"] = 1
        yield shape
