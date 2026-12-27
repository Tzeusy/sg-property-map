"""Fetches what the map needs from outside: Singapore's streets and buildings, and label fonts.

Everything lands in one directory with a record, ``assets.json``, of where it came from and its
hashes. ``home-products-build --assets`` refuses files that no longer match the record.

Traffic: one small build list per run. An extract reads about 35 MB of a build in ranges, with
two connections, and only when the build, area or zoom changed. Fonts and the extract tool are
pinned, so they are fetched once per pin.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

USER_AGENT = "PropertyAgent/1.0 (https://github.com/Tzeusy/sg-property-map)"
BUILDS_URL = "https://build-metadata.protomaps.dev/builds.json"
BUILD_URL = "https://build.protomaps.com/{build}.pmtiles"
# The map's style and the building matcher know this version of the tile layers.
SCHEMA_MAJOR = "4"
BBOX = (103.55, 1.13, 104.15, 1.50)
MAX_ZOOM = 15
CONNECTIONS = 2
EXTRACT_TIMEOUT_S = 900

TOOL_VERSION = "1.31.2"
TOOL_URL = (
    "https://github.com/protomaps/go-pmtiles/releases/download/"
    f"v{TOOL_VERSION}/go-pmtiles_{TOOL_VERSION}_Linux_{{arch}}.tar.gz"
)
TOOL_SHA256 = {
    "x86_64": "3ed7dbf4ec2e6dfe5e25b6f70d1ffc932729f93c86db353bf514dd71010a312f",
    "arm64": "f8bd47e7ea866863489cad588fbaf2f31f42e5821f7a03f009b3769f05801cb1",
}

FONTS_COMMIT = "028c18f713baecad011301ff7a69acc39bcc2ae7"
FONTS_URL = f"https://raw.githubusercontent.com/protomaps/basemaps-assets/{FONTS_COMMIT}/fonts/"
FONTS_SHA256 = {
    "Noto Sans Medium/0-255.pbf": (
        "ba2f0118dd024e3041b158e5f9eb49bc0a658019f53f458e9f5c0b8efcd79b91"
    ),
    "Noto Sans Medium/256-511.pbf": (
        "d5e801a1a5b1d409d3298c3a1e1ca76328e2314a751078833a618620e8e66e4d"
    ),
    "Noto Sans Medium/8192-8447.pbf": (
        "cc38e4956207f0edba1aaf749b61e8f6f1678ef1ad443d32ee285b21d0eb67aa"
    ),
    "Noto Sans Regular/0-255.pbf": (
        "62c6d49b15fa836eb6aa45e259c7ca6762f44b011b09e47776efbe4a6db1b397"
    ),
    "Noto Sans Regular/256-511.pbf": (
        "2eca7561f9f566bcacfda5dd04fb5880baec1328ec0f5484678289a13994de8a"
    ),
    "Noto Sans Regular/8192-8447.pbf": (
        "8ea977a587352fe31b4159ffdbc9a40be79056f2472017c742ea1e4a931864b9"
    ),
}

RECORD = "assets.json"
RETRY_STATUS = {408, 429, 500, 502, 503, 504}
ATTEMPTS = 5
MAX_BACKOFF_S = 60.0
# A good extract has thousands of buildings downtown and does not shrink much between builds.
DOWNTOWN = (1.2805, 103.8505)
MIN_BUILDINGS = 50
MIN_SIZE_RATIO = 0.7


class AssetError(RuntimeError):
    """An asset is missing, damaged or could not be fetched; the recorded ones are unchanged."""


@dataclass(frozen=True, slots=True)
class Assets:
    basemap: Path
    build: str
    fonts: Path


def sha256_file(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _read_record(root: Path) -> dict[str, Any]:
    try:
        return json.loads((root / RECORD).read_text())
    except FileNotFoundError:
        raise AssetError(f"no {RECORD} in {root}; run map-assets-refresh") from None
    except ValueError as error:
        raise AssetError(f"{root / RECORD} is unreadable: {error}") from error


def load_assets(root: Path) -> Assets:
    """The recorded files, after checking each against its hash."""
    record = _read_record(root)
    try:
        basemap, fonts = record["basemap"], record["fonts"]
        expected = {basemap["path"]: basemap["sha256"]}
        expected |= {f"{fonts['path']}/{name}": sha for name, sha in fonts["files"].items()}
        found = Assets(root / basemap["path"], basemap["build"], root / fonts["path"])
    except (KeyError, TypeError, AttributeError) as error:
        raise AssetError(f"{root / RECORD} is incomplete: {error}") from error
    for relative, sha in expected.items():
        path = root / relative
        if not path.is_file() or sha256_file(path) != sha:
            raise AssetError(f"{path} is missing or does not match {RECORD}")
    return found


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    cleaned = header_value.strip()
    if not cleaned:
        return None
    try:
        seconds = float(cleaned)
        return max(1.0, min(MAX_BACKOFF_S, seconds))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        delta = (dt - datetime.now(UTC)).total_seconds()
        return max(1.0, min(MAX_BACKOFF_S, delta))
    except (TypeError, ValueError):
        return None


def fetch(client: httpx.Client, url: str, sleep: Callable[[float], None] = time.sleep) -> bytes:
    """Retries only failures that can pass by themselves, waiting longer each time."""
    for attempt in range(1, ATTEMPTS + 1):
        retry_after: float | None = None
        try:
            response = client.get(url, headers={"User-Agent": USER_AGENT})
            if response.status_code not in RETRY_STATUS:
                response.raise_for_status()
                return response.content
            reason = f"HTTP {response.status_code}"
            retry_after = _parse_retry_after(response.headers.get("Retry-After"))
        except httpx.HTTPStatusError as error:
            raise AssetError(f"{url}: HTTP {error.response.status_code}") from error
        except httpx.TransportError as error:
            reason = str(error) or type(error).__name__
        if attempt < ATTEMPTS:
            backoff = min(MAX_BACKOFF_S, (2.0 ** (attempt - 1)) * random.uniform(1.0, 1.5))
            delay = min(MAX_BACKOFF_S, retry_after) if retry_after is not None else backoff
            sleep(delay)
    raise AssetError(f"{url}: {reason} after {ATTEMPTS} attempts")


def _fetch_pinned(client: httpx.Client, url: str, sha: str) -> bytes:
    raw = fetch(client, url)
    if hashlib.sha256(raw).hexdigest() != sha:
        raise AssetError(f"{url} does not match its pinned hash")
    return raw


def choose_build(builds: list[dict[str, Any]], wanted: str | None) -> dict[str, Any]:
    """The wanted build, or the newest one with tile layers this project understands."""
    known = {
        match[1]: b
        for b in builds
        if (match := re.fullmatch(r"(\d{8})\.pmtiles", str(b.get("key"))))
        and str(b.get("version", "")).split(".")[0] == SCHEMA_MAJOR
    }
    name = wanted or max(known, default=None)
    if name is None or name not in known:
        raise AssetError(
            f"Protomaps lists no version {SCHEMA_MAJOR} build" + (f" named {name}" if name else "")
        )
    return {**known[name], "build": name}


def _archive_member_sha256(archive_path: Path, member: str) -> str | None:
    try:
        with tarfile.open(archive_path) as tar:
            extracted = tar.extractfile(member)
            if extracted is None:
                return None
            return hashlib.sha256(extracted.read()).hexdigest()
    except (OSError, tarfile.TarError, KeyError):
        return None


def _tool(client: httpx.Client, root: Path) -> Path:
    arch = {"x86_64": "x86_64", "aarch64": "arm64"}.get(platform.machine())
    if platform.system() != "Linux" or arch is None:
        raise AssetError(f"install pmtiles {TOOL_VERSION} yourself and pass --pmtiles PATH")
    expected_sha = TOOL_SHA256[arch]
    path = root / "bin" / f"pmtiles-{TOOL_VERSION}"
    archive_path = root / "bin" / f"pmtiles-{TOOL_VERSION}.tar.gz"
    if path.is_file() and archive_path.is_file() and sha256_file(archive_path) == expected_sha:
        expected_binary_sha = _archive_member_sha256(archive_path, "pmtiles")
        if expected_binary_sha is not None and sha256_file(path) == expected_binary_sha:
            return path
    raw = _fetch_pinned(client, TOOL_URL.format(arch=arch), expected_sha)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as work:
        archive = Path(work) / "tool.tar.gz"
        archive.write_bytes(raw)
        with tarfile.open(archive) as tar:
            tar.extract("pmtiles", work, filter="data")
        binary = Path(work) / "pmtiles"
        binary.chmod(0o755)
        binary.replace(path)
        archive.replace(archive_path)
    return path


def _extract(tool: Path, url: str, target: Path) -> None:
    command = [
        str(tool),
        "extract",
        url,
        str(target),
        f"--bbox={','.join(map(str, BBOX))}",
        f"--maxzoom={MAX_ZOOM}",
        f"--download-threads={CONNECTIONS}",
        "--quiet",
    ]
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=EXTRACT_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise AssetError(f"extracting {url} failed: {error}") from error
    if done.returncode or not target.is_file():
        raise AssetError(f"extracting {url} failed: {(done.stderr or done.stdout).strip()[-500:]}")


def check_basemap(path: Path, previous_bytes: int | None = None) -> None:
    """Rejects an extract that would leave the map or the building matcher without its input."""
    import gzip

    import mapbox_vector_tile
    from pmtiles.reader import MmapSource, Reader

    from main.home_products.buildings import tile_of

    size = path.stat().st_size
    if previous_bytes and size < previous_bytes * MIN_SIZE_RATIO:
        raise AssetError(f"the new basemap is {size:,} bytes, far below {previous_bytes:,}")
    try:
        with path.open("rb") as f:
            reader = Reader(MmapSource(f))
            header = reader.header()
            raw = reader.get(MAX_ZOOM, *tile_of(*DOWNTOWN))
            tile = gzip.decompress(raw) if raw and raw[:2] == b"\x1f\x8b" else raw
            layers = mapbox_vector_tile.decode(tile) if tile else {}
    except Exception as error:  # any unreadable file is a bad extract, whatever the parser says
        raise AssetError(f"the new basemap is unreadable: {error}") from error
    keys = ("min_lon_e7", "min_lat_e7", "max_lon_e7", "max_lat_e7")
    west, south, east, north = (header[k] / 1e7 for k in keys)
    slack = 1e-5
    if (
        header["max_zoom"] != MAX_ZOOM
        or west > BBOX[0] + slack
        or south > BBOX[1] + slack
        or east < BBOX[2] - slack
        or north < BBOX[3] - slack
    ):
        raise AssetError("the new basemap does not cover Singapore at the zoom the map needs")
    count = len(layers.get("buildings", {}).get("features", []))
    if count < MIN_BUILDINGS or not {"landuse", "pois", "roads"} <= layers.keys():
        raise AssetError(f"the new basemap has {count} buildings downtown or lacks a layer")


def _refresh_basemap(
    client: httpx.Client,
    root: Path,
    current: dict[str, Any] | None,
    wanted: str | None,
    tool: Path | None,
    *,
    previous_bytes: int | None = None,
) -> dict[str, Any]:
    chosen = choose_build(json.loads(fetch(client, BUILDS_URL)), wanted)
    build, area = chosen["build"], {"bbox": list(BBOX), "max_zoom": MAX_ZOOM}
    if current and current["build"] == build and all(current[k] == v for k, v in area.items()):
        return current
    url = BUILD_URL.format(build=build)
    baseline_bytes = current["bytes"] if current else previous_bytes
    with tempfile.TemporaryDirectory(dir=root) as work:
        partial = Path(work) / "basemap.pmtiles"
        _extract(tool or _tool(client, root), url, partial)
        check_basemap(partial, baseline_bytes)
        digest = sha256_file(partial)
        target = root / f"basemap-{build}-{digest[:12]}.pmtiles"
        partial.replace(target)
    return {
        "path": target.name,
        "build": build,
        "sha256": digest,
        "bytes": target.stat().st_size,
        **area,
        "source": url,
        "source_blake3": chosen.get("b3sum"),
        "source_schema": chosen["version"],
        "tool": f"go-pmtiles {TOOL_VERSION}" if tool is None else str(tool),
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def _refresh_fonts(
    client: httpx.Client, root: Path, current: dict[str, Any] | None
) -> dict[str, Any]:
    path = f"fonts-{FONTS_COMMIT[:12]}"
    for name, sha in FONTS_SHA256.items():
        target = root / path / name
        if target.is_file() and sha256_file(target) == sha:
            continue
        raw = _fetch_pinned(client, FONTS_URL + quote(name), sha)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".partial")
        partial.write_bytes(raw)
        partial.replace(target)
    if current and current["path"] == path and current["files"] == FONTS_SHA256:
        return current
    return {
        "path": path,
        "files": FONTS_SHA256,
        "source": FONTS_URL,
        "commit": FONTS_COMMIT,
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def _valid_basemap_record(root: Path, record: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(record, dict):
        return None
    basemap = record.get("basemap")
    if not isinstance(basemap, dict):
        return None
    rel_path, expected_sha = basemap.get("path"), basemap.get("sha256")
    if not isinstance(rel_path, str) or not isinstance(expected_sha, str):
        return None
    path = root / rel_path
    return basemap if path.is_file() and sha256_file(path) == expected_sha else None


def _valid_fonts_record(root: Path, record: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(record, dict):
        return None
    fonts = record.get("fonts")
    if not isinstance(fonts, dict):
        return None
    rel_dir, files = fonts.get("path"), fonts.get("files")
    if not isinstance(rel_dir, str) or not isinstance(files, dict):
        return None
    for name, expected_sha in files.items():
        path = root / rel_dir / name
        if not path.is_file() or sha256_file(path) != expected_sha:
            return None
    return fonts


def refresh(
    root: Path, client: httpx.Client, *, build: str | None = None, tool: Path | None = None
) -> bool:
    """Brings the directory up to date; returns whether anything in the record changed."""
    root.mkdir(parents=True, exist_ok=True)
    try:
        raw_old: dict[str, Any] | None = _read_record(root)
    except AssetError:
        raw_old = None
    old_fonts = _valid_fonts_record(root, raw_old)
    old_basemap = _valid_basemap_record(root, raw_old)
    recorded_basemap = raw_old.get("basemap") if isinstance(raw_old, dict) else None
    recorded_bytes = (
        recorded_basemap.get("bytes") if isinstance(recorded_basemap, dict) else None
    )
    previous_bytes = (
        recorded_bytes
        if isinstance(recorded_bytes, int) and not isinstance(recorded_bytes, bool)
        else None
    )
    record: dict[str, Any] = {
        "schema": 1,
        "fonts": _refresh_fonts(client, root, old_fonts),
        "basemap": _refresh_basemap(
            client, root, old_basemap, build, tool, previous_bytes=previous_bytes
        ),
    }
    if old_basemap is not None and old_fonts is not None and record == raw_old:
        return False
    partial = root / f"{RECORD}.partial"
    partial.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    partial.replace(root / RECORD)
    # The build before this one stays, because Protomaps deletes old builds.
    keep = {r["path"] for r in (record["basemap"], old_basemap) if r}
    for path in root.glob("basemap-*.pmtiles"):
        if path.name not in keep:
            path.unlink()
    for path in root.glob("fonts-*"):
        if path.name != record["fonts"]["path"]:
            shutil.rmtree(path)
    return True


def run(argv: list[str] | None = None, client: httpx.Client | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="map-assets-refresh",
        description="Fetch the map's basemap extract and fonts, only where something changed.",
    )
    parser.add_argument("--out", type=Path, default=Path("build/map-assets"))
    parser.add_argument("--build", help="Protomaps build, YYYYMMDD. Defaults to the newest.")
    parser.add_argument("--pmtiles", type=Path, help="Use this program, not the pinned one.")
    args = parser.parse_args(argv)
    if args.build and not re.fullmatch(r"\d{8}", args.build):
        parser.error("--build must look like 20261224")
    try:
        with (
            client
            or httpx.Client(
                timeout=30,
                follow_redirects=True,
                headers={"User-Agent": USER_AGENT},
            )
        ) as http:
            changed = refresh(args.out, http, build=args.build, tool=args.pmtiles)
    except (AssetError, ValueError) as error:
        print(f"map-assets-refresh: {error}", file=sys.stderr)
        try:
            kept = load_assets(args.out)
        except AssetError:
            return 1
        print(f"map-assets-refresh: still using build {kept.build}", file=sys.stderr)
        # Yesterday's streets should not hold up today's prices, but a named build was a demand.
        return 1 if args.build else 0
    record = _read_record(args.out)["basemap"]
    print(f"{'updated' if changed else 'current'}: build {record['build']}, {record['sha256']}")
    return 0


def main() -> None:
    raise SystemExit(run())


if __name__ == "__main__":
    main()
