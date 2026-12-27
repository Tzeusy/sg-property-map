"""Buildings, residential sites and house numbers, from a basemap or a GeoJSON file.

Needs the ``footprints`` dependency group.
"""

from __future__ import annotations

import gzip
import json
import math
from collections import defaultdict
from collections.abc import Hashable, Iterable
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from main.home_products.rules import distance_m

ZOOM = 15
# One flat plane is accurate enough across Singapore, which spans under half a degree.
X_M, Y_M = 111_320 * math.cos(math.radians(1.35)), 110_574
SAME_PLACE_M = 50.0
# Finer corners than this cannot be seen at the closest zoom, and cost download.
DETAIL_M = 0.4
# Smaller buildings on a site are guard houses, substations and shelters.
BLOCK_MIN_M2 = 150
NEAR_LIMIT_M = 15.0


def tile_of(lat: float, lon: float) -> tuple[int, int]:
    n = 2**ZOOM
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return int((lon + 180) / 360 * n), int(y)


def _to_metres(lonlat: NDArray[np.float64]) -> NDArray[np.float64]:
    return lonlat * (X_M, Y_M)


def place(lat: float, lon: float) -> Any:
    from shapely import Point

    return Point(lon * X_M, lat * Y_M)


class Buildings:
    """Outlines with heights, the sites they stand on, and points that carry a house number.

    A part is a piece of a building with its own height, such as a tower on a podium.
    """

    def __init__(self) -> None:
        self.shapes: list[Any] = []
        self.heights: list[float | None] = []
        self.floors: list[float] = []
        self.parts: list[bool] = []
        self.keys: list[Hashable] = []
        self.sites: list[Any] = []
        self.names: list[tuple[str, Any]] = []
        self.site_names_only: list[tuple[str, Any]] = []
        self.addresses: defaultdict[str, list[tuple[float, float]]] = defaultdict(list)
        self._tree: Any = None
        self._site_tree: Any = None

    def add_outline(
        self,
        polygon: Any,
        height: float | None,
        key: Hashable,
        *,
        floor: float = 0,
        part: bool = False,
    ) -> None:
        if polygon.geom_type == "Polygon" and polygon.is_valid and not polygon.is_empty:
            self.shapes.append(polygon)
            self.heights.append(height or None)
            self.floors.append(floor)
            self.parts.append(part)
            self.keys.append(key)

    def add_site(self, polygon: Any) -> None:
        if polygon.is_valid and not polygon.is_empty:
            self.sites.append(polygon)

    def add_name(self, name: str, point: Any, *, from_building: bool = False) -> None:
        """A named residential place, which says whose site a polygon is."""
        self.names.append((name, point))
        if not from_building:
            self.site_names_only.append((name, point))

    def index(self) -> Any:
        from shapely.strtree import STRtree

        if self._tree is None:
            self._tree = STRtree(self.shapes)
        return self._tree

    def standing_on(self, area: Any) -> list[int]:
        """Outlines and parts with more than half of their ground inside ``area``."""
        found = self.index().query(area, predicate="intersects").tolist()
        return sorted(
            k for k in found if self.shapes[k].intersection(area).area > self.shapes[k].area / 2
        )

    def podiums_under(self, k: int) -> list[int]:
        """Whole outlines that contain more than half of outline/part ``k`` (podium under tower)."""
        shape = self.shapes[k]
        found = self.index().query(shape, predicate="intersects").tolist()
        return sorted(
            p
            for p in found
            if p != k
            and not self.parts[p]
            and self.shapes[p].area >= shape.area
            and shape.intersection(self.shapes[p]).area > shape.area / 2
        )

    def site_at(self, point: Any) -> int | None:
        """The smallest site around a point."""
        from shapely.strtree import STRtree

        if self._site_tree is None:
            self._site_tree = STRtree(self.sites)
        found = self._site_tree.query(point, predicate="within").tolist()
        return min(found, key=lambda k: self.sites[k].area) if found else None

    def add_address(self, number: str, lat: float, lon: float) -> None:
        known = self.addresses[number.strip().upper()]
        if all(distance_m(lat, lon, *p) > 1 for p in known):
            known.append((lat, lon))

    def nearest(self, lat: float, lon: float) -> tuple[int, float] | None:
        """Position of the closest outline and its distance; 0 metres means inside.

        Prefers non-part outlines of at least ``BLOCK_MIN_M2`` over tiny guard houses,
        shelters, or building parts when choosing a home's primary building.
        """
        if not self.shapes:
            return None
        point = place(lat, lon)
        around = self.index().query(point, predicate="within").tolist()
        whole_around = [k for k in around if not self.parts[k]]
        if whole_around:
            k = min(
                whole_around,
                key=lambda k: (self.shapes[k].area < BLOCK_MIN_M2, self.shapes[k].area, k),
            )
            return k, 0.0
        nearby = self.index().query(point.buffer(NEAR_LIMIT_M), predicate="intersects").tolist()
        if nearby:
            within = [
                (k, dist)
                for k in nearby
                if (dist := float(self.shapes[k].distance(point))) <= NEAR_LIMIT_M
            ]
            real_blocks = [
                (k, dist)
                for k, dist in within
                if not self.parts[k] and self.shapes[k].area >= BLOCK_MIN_M2
            ]
            if real_blocks:
                k, dist = min(
                    real_blocks,
                    key=lambda item: (item[1], self.shapes[item[0]].area, item[0]),
                )
                return k, dist
            if around:
                k = min(around, key=lambda k: (self.shapes[k].area, k))
                return k, 0.0
            if within:
                k, dist = min(
                    within,
                    key=lambda item: (
                        self.parts[item[0]],
                        self.shapes[item[0]].area < BLOCK_MIN_M2,
                        item[1],
                        self.shapes[item[0]].area,
                        item[0],
                    ),
                )
                return k, dist
        if around:
            k = min(around, key=lambda k: (self.shapes[k].area, k))
            return k, 0.0
        k = int(self.index().nearest(point) or 0)
        return k, float(self.shapes[k].distance(point))

    def ring(self, k: int) -> list[list[float]]:
        outer = self.shapes[k].simplify(DETAIL_M).exterior
        return [[round(x / X_M, 6), round(y / Y_M, 6)] for x, y in outer.coords]

    def address_near(
        self, number: str, lat: float, lon: float, radius_m: float
    ) -> tuple[float, float] | None:
        """The one place with this house number in reach, or None when none or several."""
        found = [p for p in self.addresses.get(number, []) if distance_m(lat, lon, *p) <= radius_m]
        if not found or any(distance_m(*found[0], *p) > SAME_PLACE_M for p in found):
            return None
        return min(found)


def _polygons(geom: Any) -> Iterable[Any]:
    if geom.is_empty:
        return
    if geom.geom_type == "Polygon":
        yield geom
    elif hasattr(geom, "geoms"):
        for sub in geom.geoms:
            yield from _polygons(sub)


def load_basemap(path: Path, places: Iterable[tuple[float, float]]) -> Buildings:
    """Reads the tiles around the given places."""
    import mapbox_vector_tile
    import shapely
    from pmtiles.reader import MmapSource, Reader

    wanted = {
        (x + dx, y + dy)
        for x, y in {tile_of(*p) for p in places}
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
    }
    out, n = Buildings(), 2**ZOOM
    # A shape cut by tile edges arrives in pieces that share an id.
    pieces: defaultdict[tuple[str, int, Any], list[Any]] = defaultdict(list)
    ident_of: dict[tuple[str, int, Any], int | None] = {}
    details: dict[tuple[str, int, Any], dict[str, Any]] = {}
    named: dict[tuple[int, str], tuple[str, Any]] = {}
    with path.open("rb") as f:
        reader = Reader(MmapSource(f))
        for tx, ty in sorted(wanted):
            raw = reader.get(ZOOM, tx, ty)
            if not raw:
                continue
            layers = mapbox_vector_tile.decode(
                gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
            )

            def lonlat(
                xy: NDArray[np.float64], extent: int, tx: int = tx, ty: int = ty
            ) -> NDArray[np.float64]:
                lon = (tx + xy[:, 0] / extent) / n * 360 - 180
                y = ty + 1 - xy[:, 1] / extent
                lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * y / n))))
                return np.column_stack([lon, lat])

            for name in ("buildings", "landuse", "pois"):
                layer = layers.get(name)
                if not layer or not layer.get("features"):
                    continue
                extent = int(layer.get("extent") or 4096)
                layer_found: list[tuple[int, dict[str, Any]]] = []
                for feat_idx, feature in enumerate(layer["features"]):
                    properties = feature["properties"]
                    is_point = feature["geometry"]["type"] == "Point"
                    if name == "buildings" and is_point:
                        if number := properties.get("addr_housenumber"):
                            at = np.array([feature["geometry"]["coordinates"]], dtype=np.float64)
                            lon, lat = lonlat(at, extent)[0]
                            out.add_address(number, float(lat), float(lon))
                    elif name == "buildings":
                        if properties.get("layer", 0) >= 0:  # not underground
                            layer_found.append((feat_idx, feature))
                    elif (
                        properties.get("kind") == "residential"
                        and is_point == (name == "pois")
                        and (
                            name == "landuse"
                            or bool(properties.get("name:en") or properties.get("name"))
                        )
                    ):
                        layer_found.append((feat_idx, feature))
                if not layer_found:
                    continue
                # Transform each layer with its own MVT extent in one vectorized call.
                shapes = shapely.transform(
                    np.array(
                        [shapely.geometry.shape(f["geometry"]) for _, f in layer_found],
                        object,
                    ),
                    lambda xy, e=extent, to=lonlat: _to_metres(to(xy, e)),
                )
                for (feat_idx, feature), shape in zip(layer_found, shapes, strict=True):
                    raw_id = feature.get("id")
                    has_id = raw_id not in (None, 0, "")
                    props = feature["properties"]
                    if name == "pois":
                        poi_name = str(props.get("name:en") or props.get("name") or "").strip()
                        if not poi_name:
                            continue
                        poi_key = (
                            (0, str(raw_id))
                            if has_id
                            else (1, f"{tx}:{ty}:{feat_idx}")
                        )
                        named[poi_key] = (poi_name, shape)
                    else:
                        if not shape.is_valid:
                            shape = shapely.make_valid(shape)
                        if shape.is_empty:
                            continue
                        if has_id and isinstance(raw_id, int) and not isinstance(raw_id, bool):
                            sort_key: tuple[str, int, Any] = (name, 0, raw_id)
                            ident: int | None = raw_id
                        elif has_id:
                            sort_key = (name, 1, str(raw_id))
                            ident = None
                        else:
                            fallback_id = f"{name}:{tx}:{ty}:{feat_idx}"
                            sort_key = (name, 2, fallback_id)
                            ident = None
                        pieces[sort_key].append(shape)
                        ident_of[sort_key] = ident
                        prev = details.get(sort_key)
                        if prev is None:
                            details[sort_key] = dict(props)
                        else:
                            # Preserve metadata (such as name/height) present on any tile piece.
                            for k, v in props.items():
                                if v is not None and prev.get(k) is None:
                                    prev[k] = v
    next_fallback_id = -1
    for sort_key, shapes in sorted(pieces.items()):
        name = sort_key[0]
        raw_ident = ident_of[sort_key]
        if raw_ident is not None:
            resolved_ident = raw_ident
        else:
            # Deterministic negative integer keeps Shape.b homogeneous for MapLibre match filters.
            resolved_ident = next_fallback_id
            next_fallback_id -= 1
        repaired = [s if s.is_valid else shapely.make_valid(s) for s in shapes]
        whole = repaired[0] if len(repaired) == 1 else shapely.union_all(repaired)
        if not whole.is_valid:
            whole = shapely.make_valid(whole)
        properties = details[sort_key]
        prop_name = str(properties.get("name:en") or properties.get("name") or "").strip()
        for part in _polygons(whole):
            if name == "landuse":
                out.add_site(part)
                if prop_name:
                    out.add_name(prop_name, part.representative_point())
            else:
                out.add_outline(
                    part,
                    properties.get("height"),
                    resolved_ident,
                    floor=properties.get("min_height") or 0,
                    part=properties.get("kind") == "building_part",
                )
                if prop_name:
                    out.add_name(prop_name, part.representative_point(), from_building=True)
    for _, (name, point) in sorted(named.items()):
        out.add_name(name, point)
    return out


def load_geojson(path: Path) -> Buildings:
    """Polygons with an optional ``height``, or ``kind`` "site" or "building_part".

    Points carry an ``addr_housenumber``, or the ``name`` of a residential place.
    """
    import shapely

    out = Buildings()
    for n, feature in enumerate(json.loads(path.read_text(encoding="utf-8"))["features"]):
        properties, geometry = feature["properties"], feature["geometry"]
        if geometry["type"] == "Point":
            lon, lat = geometry["coordinates"]
            if "name" in properties:
                out.add_name(properties["name"], place(lat, lon))
            else:
                out.add_address(properties["addr_housenumber"], lat, lon)
            continue
        shape = shapely.transform(shapely.geometry.shape(geometry), _to_metres)
        for part in getattr(shape, "geoms", [shape]):
            if properties.get("kind") == "site":
                out.add_site(part)
            else:
                out.add_outline(
                    part,
                    properties.get("height"),
                    n,
                    floor=properties.get("min_height") or 0,
                    part=properties.get("kind") == "building_part",
                )
    return out
