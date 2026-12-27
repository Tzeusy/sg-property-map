"""Parks and supermarkets from OpenStreetMap, read out of the map's own basemap extract.

The extract is on disk after ``map-assets-refresh``, so reading it makes no requests.
Needs the ``footprints`` dependency group.
"""

from __future__ import annotations

import gzip
import json
import math
from pathlib import Path
from typing import Any

from main.home_products.assets import MAX_ZOOM, load_assets
from main.home_products.rules import distance_m

KINDS = {
    "park": frozenset({"park", "nature_reserve"}),
    "supermarket": frozenset({"supermarket"}),
}
# One place is often mapped twice, as a point and as an outline.
SAME_PLACE_M = 100.0
# The boundary follows the coast, and piers and shops stand on its edge. Johor is 600 m away.
COAST_M = 150.0
_BOUNDARY = Path(__file__).parents[3] / "config/geodata_baselines/singapore_boundary.json"


def load_places(assets: Path, dataset: str) -> list[dict[str, Any]]:
    """Named places of one dataset inside Singapore, in a stable order."""
    import mapbox_vector_tile
    from pmtiles.reader import MmapSource, all_tiles
    from shapely import Point, prepare
    from shapely.geometry import shape

    kinds = KINDS[dataset]
    land = shape(json.loads(_BOUNDARY.read_text())["geometry"]).buffer(COAST_M / 111_000)
    prepare(land)
    found: dict[tuple[Any, ...], dict[str, Any]] = {}
    with load_assets(assets).basemap.open("rb") as f:
        for (zoom, x, y), raw in all_tiles(MmapSource(f)):
            if zoom != MAX_ZOOM:
                continue
            tile = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
            layer = mapbox_vector_tile.decode(tile, default_options={"y_coord_down": True}).get(
                "pois"
            )
            for feature_index, feature in enumerate(layer["features"] if layer else ()):
                tags = feature["properties"]
                name = str(tags.get("name:en") or tags.get("name") or "").strip()
                if tags.get("kind") not in kinds or not name:
                    continue
                east, south = (v / layer["extent"] for v in feature["geometry"]["coordinates"])
                # Tiles overlap a little, so a place can be in two of them.
                if not (0 <= east < 1 and 0 <= south < 1):
                    continue
                n = 2**zoom
                lon = (x + east) / n * 360 - 180
                lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + south) / n))))
                if land.contains(Point(lon, lat)):
                    raw_id = feature.get("id")
                    if isinstance(raw_id, int) and not isinstance(raw_id, bool) and raw_id > 0:
                        sort_key: tuple[Any, ...] = (0, raw_id)
                        item_id = f"osm:{raw_id}"
                    elif raw_id not in (None, 0, ""):
                        sort_key = (1, str(raw_id))
                        item_id = f"osm:{raw_id}"
                    else:
                        sort_key = (2, zoom, x, y, feature_index)
                        item_id = f"osm-tile:{zoom}:{x}:{y}:{feature_index}"
                    found[sort_key] = {
                        "id": item_id,
                        "name": name,
                        "lat": round(lat, 6),
                        "lon": round(lon, 6),
                    }
    kept: dict[str, list[dict[str, Any]]] = {}
    for _, place in sorted(found.items()):
        same = kept.setdefault(place["name"].casefold(), [])
        here = place["lat"], place["lon"]
        if all(distance_m(*here, p["lat"], p["lon"]) > SAME_PLACE_M for p in same):
            same.append(place)
    return sorted((p for same in kept.values() for p in same), key=lambda p: p["id"])
