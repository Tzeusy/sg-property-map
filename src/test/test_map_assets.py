"""Fetching the map's basemap and fonts, and checking a site before it is published.

Spec: REQ-property-map-data-products-006, REQ-property-map-data-products-012,
REQ-property-map-data-products-013, REQ-property-map-data-products-014.
No test reaches the network.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import tarfile
from collections import Counter
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path
from typing import Any

import httpx
import mapbox_vector_tile
import pytest
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer

from main.geodata import basemap_places
from main.home_products import assets, publish
from main.home_products.__main__ import check, run
from main.home_products.assets import AssetError
from main.home_products.buildings import tile_of
from main.home_products.source import SourceError, active_datasets

ROOT = Path(__file__).parents[2]
CITY = ROOT / "web" / "fixtures" / "city"
FONTS = {f"Noto Sans {w}/0-255.pbf": f"glyphs {w}".encode() for w in ("Regular", "Medium")}


Poi = tuple[int, str, str, float, float]


def poi_tiles(pois: list[Poi]) -> dict[tuple[int, int], list[dict[str, Any]]]:
    tiles: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for number, kind, name, lat, lon in pois:
        n = 2**15
        x = (lon + 180) / 360 * n
        y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
        point = [round((x % 1) * 4096), round((1 - y % 1) * 4096)]
        tags = {"kind": kind, "name": name} if name else {"kind": kind}
        geometry = {"type": "Point", "coordinates": point}
        feature = {"id": number, "geometry": geometry, "properties": tags}
        tiles.setdefault((int(x), int(y)), []).append(feature)
    return tiles


def places_file(path: Path, pois: list[Poi]) -> Path:
    """An extract that holds only these places."""
    tiles = {
        zxy_to_tileid(15, *at): mapbox_vector_tile.encode([{"name": "pois", "features": found}])
        for at, found in poi_tiles(pois).items()
    }
    with path.open("wb") as f:
        writer = Writer(f)
        for number, raw in sorted(tiles.items()):
            writer.write_tile(number, raw)
        writer.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.NONE}, {})
    return path


def extract_file(path: Path, *, buildings: int = 60, max_zoom: int = 15) -> Path:
    square = {"type": "Polygon", "coordinates": [[[0, 0], [9, 0], [9, 9], [0, 9], [0, 0]]]}
    layers = [
        {"name": n, "features": [{"geometry": square, "properties": {}}] * count}
        for n, count in (("buildings", buildings), ("landuse", 1), ("pois", 1), ("roads", 1))
    ]
    x, y = tile_of(*assets.DOWNTOWN)
    west, south, east, north = (round(v * 1e7) for v in assets.BBOX)
    with path.open("wb") as f:
        writer = Writer(f)
        writer.write_tile(
            zxy_to_tileid(max_zoom, x >> (15 - max_zoom), y >> (15 - max_zoom)),
            mapbox_vector_tile.encode(layers),
        )
        header = {
            "tile_type": TileType.MVT,
            "tile_compression": Compression.NONE,
            "min_lon_e7": west,
            "min_lat_e7": south,
            "max_lon_e7": east,
            "max_lat_e7": north,
            "center_zoom": 12,
            "center_lon_e7": west,
            "center_lat_e7": south,
        }
        writer.finalize(header, {})
    return path


class Upstream:
    """Stands in for Protomaps, GitHub and the extract program."""

    def __init__(self, work: Path) -> None:
        self.calls: Counter[str] = Counter()
        self.builds = [("20261222", "4.15.2"), ("20261223", "4.15.2"), ("20261224", "5.0.0")]
        self.down = False
        self.served = extract_file(work / "served.pmtiles")
        self.log = work / "extracts"
        self.tool = work / "pmtiles"
        self.tool.write_text(f'#!/bin/sh\necho "$2 $*" >> "{self.log}"\ncp "{self.served}" "$3"\n')
        self.tool.chmod(0o755)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls[url] += 1
        if self.down:
            return httpx.Response(404)
        if url == assets.BUILDS_URL:
            return httpx.Response(
                200, json=[{"key": f"{b}.pmtiles", "version": v} for b, v in self.builds]
            )
        name = request.url.path.split("/fonts/")[1]
        return httpx.Response(200, content=FONTS[name])

    @property
    def extracts(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []

    def refresh(self, out: Path, *extra: str) -> int:
        client = httpx.Client(transport=httpx.MockTransport(self))
        return assets.run(["--out", str(out), "--pmtiles", str(self.tool), *extra], client)


@pytest.fixture
def upstream(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Upstream:
    pins = {name: hashlib.sha256(raw).hexdigest() for name, raw in FONTS.items()}
    monkeypatch.setattr(assets, "FONTS_SHA256", pins)
    return Upstream(tmp_path)


def test_fetches_the_newest_build_it_understands_and_records_it(
    upstream: Upstream, tmp_path: Path
) -> None:
    out = tmp_path / "assets"
    assert upstream.refresh(out) == 0
    record = json.loads((out / "assets.json").read_text())["basemap"]
    # The newest build has tile layers of another major version.
    assert record["build"] == "20261223"
    assert record["source"].endswith("/20261223.pmtiles")
    found = assets.load_assets(out)
    assert assets.sha256_file(found.basemap) == record["sha256"]
    assert {p.name for p in found.fonts.rglob("*.pbf")} == {"0-255.pbf"}
    (extract,) = upstream.extracts
    assert "--bbox=103.55,1.13,104.15,1.5 --maxzoom=15 --download-threads=2" in extract


def test_fetches_nothing_again_until_something_changes(upstream: Upstream, tmp_path: Path) -> None:
    out = tmp_path / "assets"
    upstream.refresh(out)
    before = (out / "assets.json").read_bytes()
    assert upstream.refresh(out) == 0
    assert (out / "assets.json").read_bytes() == before
    assert len(upstream.extracts) == 1
    assert upstream.calls.pop(assets.BUILDS_URL) == 2
    assert set(upstream.calls.values()) == {1}

    upstream.builds.append(("20261225", "4.16.0"))
    assert upstream.refresh(out) == 0
    assert assets.load_assets(out).build == "20261225"
    upstream.builds.append(("20261226", "4.16.0"))
    upstream.refresh(out)
    # Protomaps deletes old builds, so the one before the current one is kept.
    assert sorted(p.name[:16] for p in out.glob("basemap-*")) == [
        "basemap-20261225",
        "basemap-20261226",
    ]


def test_damaged_files_are_fetched_again(upstream: Upstream, tmp_path: Path) -> None:
    out = tmp_path / "assets"
    upstream.refresh(out)
    found = assets.load_assets(out)
    found.basemap.write_bytes(b"cut short")
    (found.fonts / "Noto Sans Medium" / "0-255.pbf").unlink()
    with pytest.raises(AssetError, match="does not match"):
        assets.load_assets(out)
    assert upstream.refresh(out) == 0
    assert assets.load_assets(out).build == "20261223"


@pytest.mark.parametrize("bad", ["few buildings", "wrong zoom", "not tiles", "too small"])
def test_a_bad_extract_never_replaces_a_good_one(
    upstream: Upstream, tmp_path: Path, bad: str, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "assets"
    upstream.refresh(out)
    before = (out / "assets.json").read_bytes()
    if bad == "few buildings":
        extract_file(upstream.served, buildings=3)
    elif bad == "wrong zoom":
        extract_file(upstream.served, max_zoom=14)
    elif bad == "not tiles":
        upstream.served.write_bytes(b"<html>" * 9999)
    else:
        record = json.loads(before)
        record["basemap"]["bytes"] *= 2
        before = json.dumps(record).encode()
        (out / "assets.json").write_bytes(before)
    upstream.builds.append(("20261225", "4.16.0"))
    assert upstream.refresh(out) == 0
    assert "still using build 20261223" in capsys.readouterr().err
    assert (out / "assets.json").read_bytes() == before
    assert assets.load_assets(out).build == "20261223"
    # Someone who names a build must hear that they did not get it.
    assert upstream.refresh(out, "--build", "20261225") == 1


def test_an_outage_without_a_cache_fails(upstream: Upstream, tmp_path: Path) -> None:
    upstream.down = True
    assert upstream.refresh(tmp_path / "assets") == 1
    assert not (tmp_path / "assets" / "assets.json").exists()


def test_a_font_that_does_not_match_its_pin_is_refused(
    upstream: Upstream, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(assets.FONTS_SHA256, "Noto Sans Medium/0-255.pbf", "0" * 64)
    assert upstream.refresh(tmp_path / "assets") == 1


@pytest.mark.parametrize(("status", "calls"), [(503, 5), (429, 5), (404, 1), (403, 1)])
def test_only_passing_failures_are_retried(status: int, calls: int) -> None:
    seen, waits = Counter[str](), list[float]()

    def answer(request: httpx.Request) -> httpx.Response:
        seen[request.url.host] += 1
        return httpx.Response(status)

    client = httpx.Client(transport=httpx.MockTransport(answer))
    with pytest.raises(AssetError, match=str(status)):
        assets.fetch(client, "https://example.invalid/x", waits.append)
    assert seen.total() == calls
    assert len(waits) == calls - 1
    assert all(b > a >= 1 for a, b in pairwise(waits))


def test_an_export_names_its_active_datasets(tmp_path: Path) -> None:
    assert active_datasets(tmp_path) == tmp_path

    def manifest(*paths: str) -> None:
        datasets = {str(n): {"path": p} for n, p in enumerate(paths)}
        (tmp_path / "manifest.json").write_text(json.dumps({"datasets": datasets}))

    manifest("revisions/rev-b/datasets/a.json", "revisions/rev-b/datasets/geodata/b.json.gz")
    assert active_datasets(tmp_path) == tmp_path / "revisions" / "rev-b" / "datasets"
    manifest("revisions/rev-a/datasets/a.json", "revisions/rev-b/datasets/b.json")
    with pytest.raises(SourceError):
        active_datasets(tmp_path)


@pytest.fixture
def site(upstream: Upstream, tmp_path: Path) -> Path:
    upstream.refresh(tmp_path / "assets")
    site = tmp_path / "site"
    source = ["--source", str(CITY), "--buildings", str(CITY / "buildings.geojson")]
    made = [*source, "--assets", str(tmp_path / "assets"), "--out", str(site / "homes")]
    assert run(made) == 0
    (site / "index.html").write_text('<script src="/sg-property-map/assets/index.js"></script>')
    return site


def active(site: Path) -> dict[str, Any]:
    return json.loads((site / "homes" / "manifest.json").read_text())


def _drop_basemap(site: Path) -> None:
    (site / "homes" / active(site)["basemap"]["path"]).unlink()


def _drop_shard(site: Path) -> None:
    (site / "homes" / active(site)["revision"] / "tx" / "0.json.gz").unlink()


def _change_index(site: Path) -> None:
    path = site / "homes" / active(site)["products"]["home_index"]["path"]
    index = publish.decode(path.read_bytes())
    i = next(i for i, v in enumerate(index["homes"]["psf"]) if v)
    index["homes"]["psf"][i] += 1
    path.write_bytes(publish.encode(index))


def _wrong_base(site: Path) -> None:
    (site / "index.html").write_text('<script src="/assets/index.js"></script>')


@pytest.mark.parametrize("harm", [_drop_basemap, _drop_shard, _change_index, _wrong_base])
def test_a_harmed_site_is_not_published(site: Path, harm: Callable[[Path], None]) -> None:
    arguments = [str(site), "--base", "/sg-property-map/"]
    assert check(arguments) == 0
    harm(site)
    assert check(arguments) == 1


def test_the_manifest_carries_the_recorded_build(site: Path) -> None:
    assert active(site)["basemap"]["source_build"] == "20261223"


def test_publishing_a_site_pushes_exactly_that_site(site: Path, tmp_path: Path) -> None:
    git = shutil.which("git") or "git"
    target = tmp_path / "sg-property-map.git"
    subprocess.run([git, "init", "--bare", "-q", "-b", "main", str(target)], check=True)
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env |= {"GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid"}
    env |= {"GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    # The gate has no uv; this stands in for `uv run --frozen map-site-check ...`.
    uv = tmp_path / "bin" / "uv"
    uv.parent.mkdir()
    code = "import sys; from main.home_products.__main__ import check; "
    code += "sys.exit(check(sys.argv[4:]))"
    uv.write_text(f"#!/bin/sh\nexec '{sys.executable}' -c '{code}' \"$@\"\n")
    uv.chmod(0o755)
    env |= {"PATH": f"{uv.parent}:{env['PATH']}", "PYTHONPATH": str(ROOT / "src")}
    script = ROOT / "scripts" / "publish_static_public_to_repo.sh"
    command = [str(script), "--site", str(site), "--target-repo", str(target)]
    subprocess.run(command, check=True, env=env, capture_output=True, text=True)
    listing = [git, "-C", str(target), "ls-tree", "-r", "--name-only", "-z", "gh-pages"]
    names = set(subprocess.check_output(listing, text=True).split("\0"))
    built = {str(p.relative_to(site)) for p in site.rglob("*") if p.is_file()}
    assert built <= names
    assert {"LICENSE", "README.md", ".nojekyll"} <= names
    # Default publish targets gh-pages without creating commits on main.
    main_ref = subprocess.run(
        [git, "-C", str(target), "rev-parse", "--verify", "refs/heads/main"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert main_ref.returncode != 0

    _drop_shard(site)
    failed = subprocess.run(command, check=False, env=env, capture_output=True, text=True)
    assert failed.returncode != 0
    assert "missing: tx/0.json.gz" in failed.stderr


def test_publishing_never_leaks_authenticated_origin_url_into_commit_message(
    site: Path, tmp_path: Path
) -> None:
    git = shutil.which("git") or "git"
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env |= {
        "GIT_AUTHOR_NAME": "T",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "T",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
    }

    # Build a minimal source repo clone whose origin URL embeds credentials and a private fork.
    source_repo = tmp_path / "src-repo"
    (source_repo / "scripts").mkdir(parents=True)
    (source_repo / "static-public").mkdir(parents=True)
    script_copy = source_repo / "scripts" / "publish_static_public_to_repo.sh"
    shutil.copy2(ROOT / "scripts" / "publish_static_public_to_repo.sh", script_copy)
    shutil.copy2(ROOT / "LICENSE", source_repo / "LICENSE")
    shutil.copy2(ROOT / "static-public" / "README.md", source_repo / "static-public" / "README.md")
    subprocess.run([git, "init", "-q", "-b", "main", str(source_repo)], check=True, env=env)
    subprocess.run(
        [
            git,
            "-C",
            str(source_repo),
            "remote",
            "add",
            "origin",
            "https://user:fake-token@github.com/private/fork.git",
        ],
        check=True,
        env=env,
    )
    subprocess.run([git, "-C", str(source_repo), "add", "-A"], check=True, env=env)
    subprocess.run(
        [git, "-C", str(source_repo), "commit", "-qm", "seed"],
        check=True,
        env=env,
    )

    target = tmp_path / "sg-property-map.git"
    subprocess.run([git, "init", "--bare", "-q", "-b", "main", str(target)], check=True, env=env)

    uv = tmp_path / "bin" / "uv"
    uv.parent.mkdir()
    code = "import sys; from main.home_products.__main__ import check; "
    code += "sys.exit(check(sys.argv[4:]))"
    uv.write_text(f"#!/bin/sh\nexec '{sys.executable}' -c '{code}' \"$@\"\n")
    uv.chmod(0o755)
    env |= {"PATH": f"{uv.parent}:{env['PATH']}", "PYTHONPATH": str(ROOT / "src")}

    subprocess.run(
        [str(script_copy), "--site", str(site), "--target-repo", str(target)],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )

    commit_msg = subprocess.check_output(
        [git, "-C", str(target), "log", "-1", "--format=%B", "gh-pages"],
        text=True,
        env=env,
    )
    assert "Tzeusy/sg-property-map@" in commit_msg
    assert "fake-token" not in commit_msg
    assert "private/fork" not in commit_msg
    assert "user:" not in commit_msg


def test_places_are_named_unique_and_in_singapore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pois = [
        (1, "supermarket", "FairPrice", 1.2800, 103.8500),
        (2, "supermarket", "Fairprice", 1.2804, 103.8501),  # the same shop, mapped twice
        (3, "supermarket", "FairPrice", 1.3500, 103.8500),  # another branch
        (4, "supermarket", "", 1.3000, 103.8300),
        (5, "supermarket", "Jaya Grocer", 1.4800, 103.7600),  # Johor Bahru
        (6, "supermarket", "Top 100", 1.1400, 104.0200),  # Batam
        (7, "park", "Fort Canning Park", 1.2950, 103.8460),
        (8, "nature_reserve", "Labrador Nature Reserve", 1.2660, 103.8020),
        (9, "garden", "Rooftop garden", 1.3000, 103.8500),
    ]
    file = places_file(tmp_path / "basemap.pmtiles", pois)
    found = assets.Assets(file, "20261224", tmp_path)
    monkeypatch.setattr(basemap_places, "load_assets", lambda _: found)
    shops = basemap_places.load_places(tmp_path, "supermarket")
    assert [p["id"] for p in shops] == ["osm:1", "osm:3"]
    assert shops[0]["lat"] == pytest.approx(1.28, abs=1e-4)
    assert shops[0]["lon"] == pytest.approx(103.85, abs=1e-4)
    parks = basemap_places.load_places(tmp_path, "park")
    assert [p["name"] for p in parks] == ["Fort Canning Park", "Labrador Nature Reserve"]


# --- Wave 1 regression tests (S4-01, S4-03, S4-05, S4-06, S5-05, SF-04) ---


def test_load_basemap_multi_tile_per_layer_extents_seam_repair_and_names(tmp_path: Path) -> None:
    from main.home_products.buildings import load_basemap, place

    tx, ty = tile_of(1.3000, 103.8500)
    n = 2**15
    # Exact geographical centre of tile (tx, ty) so extent-2048 [200..1800] encloses it
    # whereas transforming with buildings' extent=4096 would wrongly shift it off-centre!
    mid_lon = (tx + 0.5) / n * 360 - 180
    mid_lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (ty + 0.5) / n))))

    tile1_layers = [
        {
            "name": "buildings",
            "features": [
                {
                    "id": 101,
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [3900, 1800],
                                [4096, 1800],
                                [4096, 2200],
                                [3900, 2200],
                                [3900, 1800],
                            ]
                        ],
                    },
                    "properties": {"height": 48},
                },
                {
                    "id": 102,
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [1000, 1000],
                                [1600, 1000],
                                [1600, 1600],
                                [1000, 1600],
                                [1000, 1000],
                            ]
                        ],
                    },
                    "properties": {"height": 60, "name": "Skyline Tower"},
                },
                {
                    # ID-less building feature #1 -> deterministic negative integer fallback key.
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [2000, 1000],
                                [2300, 1000],
                                [2300, 1300],
                                [2000, 1300],
                                [2000, 1000],
                            ]
                        ],
                    },
                    "properties": {"height": 30},
                },
                {
                    # ID-less building feature #2 -> second distinct negative integer fallback key.
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [2400, 1000],
                                [2700, 1000],
                                [2700, 1300],
                                [2400, 1300],
                                [2400, 1000],
                            ]
                        ],
                    },
                    "properties": {"height": 32},
                },
            ],
        },
        {
            "name": "landuse",
            "features": [
                {
                    "id": 201,
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [200, 200],
                                [1800, 200],
                                [1800, 1800],
                                [200, 1800],
                                [200, 200],
                            ]
                        ],
                    },
                    "properties": {"kind": "residential", "name": "Emerald Gardens"},
                }
            ],
        },
        {
            "name": "pois",
            "features": [
                {
                    "geometry": {"type": "Point", "coordinates": [4096, 4096]},
                    "properties": {"kind": "residential", "name": "Point Residence"},
                },
                {
                    "geometry": {"type": "Point", "coordinates": [4500, 4500]},
                    "properties": {"kind": "residential", "name": "Second Unnamed-ID POI"},
                },
            ],
        },
    ]

    # Adjacent east tile (tx + 1, ty):
    # - continuation of building id=101 across the tile seam (self-intersecting bowtie
    #   verifying shapely.make_valid repairs seam polygons before union).
    tile2_layers = [
        {
            "name": "buildings",
            "features": [
                {
                    "id": 101,
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [0, 1800],
                                [220, 1800],
                                [0, 2200],
                                [220, 2200],
                                [0, 1800],
                            ]
                        ],
                    },
                    "properties": {"height": 48},
                }
            ],
        }
    ]

    pmtiles_path = tmp_path / "multi_tile.pmtiles"
    with pmtiles_path.open("wb") as f:
        writer = Writer(f)
        tile1_raw = mapbox_vector_tile.encode(
            tile1_layers,
            per_layer_options={
                "buildings": {"extents": 4096},
                "landuse": {"extents": 2048},
                "pois": {"extents": 8192},
            },
        )
        tile2_raw = mapbox_vector_tile.encode(
            tile2_layers,
            per_layer_options={"buildings": {"extents": 4096}},
        )
        for tile_id, raw in sorted(
            [(zxy_to_tileid(15, tx, ty), tile1_raw), (zxy_to_tileid(15, tx + 1, ty), tile2_raw)]
        ):
            writer.write_tile(tile_id, raw)
        writer.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.NONE}, {})

    loaded = load_basemap(pmtiles_path, [(mid_lat, mid_lon)])

    # Building 101 was repaired and unioned across the two tiles, and building 102 is present.
    assert 101 in loaded.keys
    assert 102 in loaded.keys
    # All building keys (including id-less fallback buildings) must be homogeneous integers
    # (negative ints for fallbacks) so MapLibre style match filters never see strings.
    assert all(isinstance(k, int) and not isinstance(k, bool) for k in loaded.keys)
    fallback_keys = sorted(k for k in loaded.keys if isinstance(k, int) and k < 0)
    assert fallback_keys == [-2, -1]
    # Landuse polygon (extent=2048) encloses tile centre (4096 would shift it off-centre).
    assert len(loaded.sites) == 1
    assert loaded.site_at(place(mid_lat, mid_lon)) == 0
    # Names from landuse, buildings, and BOTH id-less POIs were ingested without colliding.
    ingested_names = {name for name, _ in loaded.names}
    assert {
        "Emerald Gardens",
        "Skyline Tower",
        "Point Residence",
        "Second Unnamed-ID POI",
    } <= ingested_names
    # Point Residence POI (extent=8192 -> midpoint 4096,4096) sits inside the landuse site!
    poi_point = next(pt for name, pt in loaded.names if name == "Point Residence")
    assert loaded.site_at(poi_point) == 0


def test_basemap_places_handles_missing_poi_ids_without_collision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tx, ty = tile_of(1.2950, 103.8460)
    # Two distinct parks strictly inside the same tile (tx, ty), >300 m apart, with NO "id" field.
    layer = {
        "name": "pois",
        "features": [
            {
                "geometry": {"type": "Point", "coordinates": [1024, 1024]},
                "properties": {"kind": "park", "name": "Alpha Park"},
            },
            {
                "geometry": {"type": "Point", "coordinates": [3072, 3072]},
                "properties": {"kind": "park", "name": "Beta Park"},
            },
        ],
    }
    path = tmp_path / "no_ids.pmtiles"
    with path.open("wb") as f:
        writer = Writer(f)
        writer.write_tile(zxy_to_tileid(15, tx, ty), mapbox_vector_tile.encode([layer]))
        writer.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.NONE}, {})

    found = assets.Assets(path, "20261224", tmp_path)
    monkeypatch.setattr(basemap_places, "load_assets", lambda _: found)
    parks = basemap_places.load_places(tmp_path, "park")
    assert [p["name"] for p in parks] == ["Alpha Park", "Beta Park"]
    assert len({p["id"] for p in parks}) == 2


def test_check_site_catches_missing_catalog_page(site: Path) -> None:
    arguments = [str(site), "--base", "/sg-property-map/"]
    assert check(arguments) == 0
    page = site / "homes" / active(site)["revision"] / "catalog" / "hdb_resale-0.json.gz"
    page.unlink()
    assert check(arguments) == 1


def test_tool_verifies_cached_binary_sha_and_redownloads_on_tamper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arch = {"x86_64": "x86_64", "aarch64": "arm64"}.get(platform.machine())
    assert arch is not None

    binary_bytes = b"#!/bin/sh\necho pmtiles-ok\n"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo(name="pmtiles")
        info.size = len(binary_bytes)
        tar.addfile(info, io.BytesIO(binary_bytes))
    archive_bytes = buf.getvalue()
    archive_sha = hashlib.sha256(archive_bytes).hexdigest()

    monkeypatch.setitem(assets.TOOL_SHA256, arch, archive_sha)
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=archive_bytes)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    # First call downloads & verifies archive.
    tool_path = assets._tool(client, tmp_path)
    assert calls == 1
    assert tool_path.read_bytes() == binary_bytes

    # Second call reuses verified cached binary with zero network requests.
    assert assets._tool(client, tmp_path) == tool_path
    assert calls == 1

    # Tampering with the cached binary forces verification failure and clean re-download.
    tool_path.write_bytes(b"#!/bin/sh\necho tampered\n")
    assert assets._tool(client, tmp_path) == tool_path
    assert calls == 2
    assert tool_path.read_bytes() == binary_bytes


def test_refresh_repairs_damaged_font_without_discarding_intact_basemap(
    upstream: Upstream, tmp_path: Path
) -> None:
    out = tmp_path / "assets"
    assert upstream.refresh(out) == 0
    assert len(upstream.extracts) == 1

    # Delete a single font while leaving basemap intact.
    found = assets.load_assets(out)
    (found.fonts / "Noto Sans Medium" / "0-255.pbf").unlink()
    # Refresh must repair the missing font WITHOUT re-extracting the intact basemap.
    assert upstream.refresh(out) == 0
    assert len(upstream.extracts) == 1
    assert assets.load_assets(out).build == "20261223"


def test_fetch_honors_retry_after_caps_backoff_and_sends_project_user_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_ua: list[str] = []
    waits: list[float] = []
    responses = [
        httpx.Response(429, headers={"Retry-After": "12"}),
        httpx.Response(429, headers={"Retry-After": "300"}),
        httpx.Response(200, content=b"ok"),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        seen_ua.append(request.headers.get("User-Agent", ""))
        return responses.pop(0)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert assets.fetch(client, "https://example.invalid/data", waits.append) == b"ok"
    assert waits == [12.0, 60.0]
    assert all(ua == assets.USER_AGENT for ua in seen_ua)

    # Even with large ATTEMPTS, jittered exponential backoff never exceeds 60.0s.
    monkeypatch.setattr(assets, "ATTEMPTS", 9)
    capped_waits: list[float] = []
    always_503 = httpx.Client(transport=httpx.MockTransport(lambda _req: httpx.Response(503)))
    with pytest.raises(AssetError, match="503"):
        assets.fetch(always_503, "https://example.invalid/slow", capped_waits.append)
    assert len(capped_waits) == 8
    assert all(1.0 <= w <= 60.0 for w in capped_waits)


def test_build_map_site_script_leaves_active_manifest_unchanged_on_budget_failure(
    tmp_path: Path,
) -> None:
    script = ROOT / "scripts" / "build_map_site.sh"
    subprocess.run(["bash", "-n", str(script)], check=True)

    # Set up a fake workspace root mirroring scripts/build_map_site.sh layout.
    fake_root = tmp_path / "repo"
    (fake_root / "scripts").mkdir(parents=True)
    shutil.copy2(script, fake_root / "scripts" / "build_map_site.sh")
    (fake_root / "web" / "node_modules" / ".bin").mkdir(parents=True)
    (fake_root / "web" / "tools").mkdir(parents=True)
    (fake_root / "web" / "dist").mkdir(parents=True)

    # Stub vite build succeeds.
    vite = fake_root / "web" / "node_modules" / ".bin" / "vite"
    vite.write_text("#!/bin/sh\nmkdir -p \"$3\"\necho '<html/>' > \"$3/index.html\"\n")
    vite.chmod(0o755)
    # Stub budgets.mjs fails (simulating over-budget build).
    (fake_root / "web" / "tools" / "budgets.mjs").write_text("process.exit(1)\n")
    # Stub uv writes a NEW revision into whatever --out directory it was given.
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    uv = fake_bin / "uv"
    uv.write_text(
        "#!/bin/sh\n"
        "while [ $# -gt 0 ]; do\n"
        "  if [ \"$1\" = \"--out\" ]; then OUT_DIR=\"$2\"; shift 2; else shift; fi\n"
        "done\n"
        "mkdir -p \"$OUT_DIR/rev-new\"\n"
        "echo '{\"revision\":\"rev-new\"}' > \"$OUT_DIR/manifest.json\"\n"
    )
    uv.chmod(0o755)

    out_site = tmp_path / "site"
    (out_site / "homes" / "rev-old").mkdir(parents=True)
    active_manifest = out_site / "homes" / "manifest.json"
    active_manifest.write_text('{"revision":"rev-old"}\n')

    env = {**os.environ, "PATH": f"{fake_bin}:{os.environ['PATH']}"}
    result = subprocess.run(
        [
            str(fake_root / "scripts" / "build_map_site.sh"),
            "--source",
            str(tmp_path),
            "--assets",
            str(tmp_path),
            "--out",
            str(out_site),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert active_manifest.read_text() == '{"revision":"rev-old"}\n'
    assert not list(out_site.glob(".homes-staging.*"))

    # Happy path: when budgets.mjs succeeds, manifest.json atomically promotes over existing homes/.
    (fake_root / "web" / "tools" / "budgets.mjs").write_text("process.exit(0)\n")
    ok = subprocess.run(
        [
            str(fake_root / "scripts" / "build_map_site.sh"),
            "--source",
            str(tmp_path),
            "--assets",
            str(tmp_path),
            "--out",
            str(out_site),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok.returncode == 0, ok.stderr
    assert active_manifest.read_text() == '{"revision":"rev-new"}\n'
    assert (out_site / "homes" / "rev-new").is_dir()
    assert (out_site / "index.html").is_file()
    assert (out_site / ".nojekyll").is_file()
    assert not (out_site / "homes" / "manifest.json.partial").exists()
    assert not list(out_site.glob(".homes-staging.*"))


def test_refresh_and_publish_script_fails_closed_without_ura_key_and_stages_export(
    tmp_path: Path,
) -> None:
    script = ROOT / "scripts" / "refresh_and_publish.sh"
    subprocess.run(["bash", "-n", str(script)], check=True)

    # Test 1: missing URA_API_ACCESS_KEY without --allow-stale-ura fails closed before DB init.
    fake_root = tmp_path / "repo"
    (fake_root / "scripts").mkdir(parents=True)
    shutil.copy2(script, fake_root / "scripts" / "refresh_and_publish.sh")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    uv = fake_bin / "uv"
    uv.write_text(
        f"#!/bin/sh\n"
        f"if [ \"$1\" = \"run\" ] && [ \"$2\" = \"python\" ]; then\n"
        f"  shift 2\n"
        f"  exec '{sys.executable}' \"$@\"\n"
        f"fi\n"
        f"if [ \"$1\" = \"run\" ] && [ \"$2\" = \"public-map-export\" ]; then\n"
        f"  if [ \"${{FAIL_EXPORT:-0}}\" = \"1\" ]; then exit 1; fi\n"
        f"  while [ $# -gt 0 ]; do\n"
        f"    if [ \"$1\" = \"--output-dir\" ]; then DIR=\"$2\"; shift 2; else shift; fi\n"
        f"  done\n"
        f"  mkdir -p \"$DIR\"\n"
        f"  echo 'new-export' > \"$DIR/marker.txt\"\n"
        f"  exit 0\n"
        f"fi\n"
        f"exit 0\n"
    )
    uv.chmod(0o755)

    base_env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"URA_API_ACCESS_KEY", "DATABASE_URL"}
    }
    base_env |= {
        "PATH": f"{fake_bin}:{os.environ['PATH']}",
        "PYTHONPATH": str(ROOT / "src"),
        "DATABASE_URL": "postgresql+asyncpg://user:pass@localhost:5432/test",
        "URA_API_ACCESS_KEY": "",
    }
    no_key = subprocess.run(
        [
            str(fake_root / "scripts" / "refresh_and_publish.sh"),
            "--skip-geodata",
            "--skip-assets",
            "--skip-export",
            "--dry-run",
        ],
        env=base_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert no_key.returncode == 2
    assert "URA_API_ACCESS_KEY" in no_key.stderr

    # Test 2: Phase 3 export stages into build/static-public-map.staging and preserves
    # existing build/static-public-map if export fails!
    existing = fake_root / "build" / "static-public-map"
    existing.mkdir(parents=True)
    (existing / "marker.txt").write_text("previous-good-export\n")
    failed_export = subprocess.run(
        [
            str(fake_root / "scripts" / "refresh_and_publish.sh"),
            "--skip-ingest",
            "--skip-assets",
            "--dry-run",
        ],
        env={**base_env, "FAIL_EXPORT": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert failed_export.returncode != 0
    assert (existing / "marker.txt").read_text() == "previous-good-export\n"
    assert not (fake_root / "build" / "static-public-map.staging").exists()

    # Test 3: Happy-path Phase 3 export atomically swaps staging over existing directory.
    (fake_root / "scripts" / "build_map_site.sh").write_text("#!/bin/sh\nexit 0\n")
    (fake_root / "scripts" / "build_map_site.sh").chmod(0o755)
    ok_export = subprocess.run(
        [
            str(fake_root / "scripts" / "refresh_and_publish.sh"),
            "--skip-ingest",
            "--skip-assets",
            "--skip-npm-ci",
            "--dry-run",
        ],
        env={**base_env, "FAIL_EXPORT": "0"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok_export.returncode == 0, ok_export.stderr
    assert (existing / "marker.txt").read_text() == "new-export\n"
    assert not (fake_root / "build" / "static-public-map.staging").exists()
    assert not (fake_root / "build" / "static-public-map.prev").exists()
