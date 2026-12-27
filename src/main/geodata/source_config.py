"""Configuration loader for geodata source policies."""

from __future__ import annotations

import asyncio
import csv
import html
import io
import json
import random
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import httpx
import yaml
from sqlalchemy.ext.asyncio import AsyncSession

from main.config.logging import get_logger
from main.geodata.adapters import GEO_DATASET_KEYS
from main.services.geocoding import create_geocoding_service
from main.services.property_coordinate_overrides import (
    load_property_coordinate_overrides,
    normalize_property_override_key,
)

logger = get_logger(__name__, service="geodata_source_config")

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_CONFIG_PATH = _PROJECT_ROOT / "config" / "geodata_sources.yaml"
_STATION_CODE_LOOKUP_PATH = (
    _PROJECT_ROOT / "config" / "geodata_baselines" / "station_code_lookup.json"
)
_SHOPPING_MALL_LOCATION_OVERRIDES_PATH = (
    _PROJECT_ROOT / "config" / "geodata_baselines" / "shopping_mall_location_overrides.yaml"
)
_SHOPPING_MALL_LOCATION_OVERRIDES_JSON_PATH = (
    _PROJECT_ROOT / "config" / "geodata_baselines" / "shopping_mall_location_overrides.json"
)
_GEODATA_COORDINATE_OVERRIDES_PATH = (
    _PROJECT_ROOT / "config" / "geodata_coordinate_overrides.yaml"
)

# Suffixes stripped from shapefile stn_nam_de values before name-matching.
_STATION_SUFFIX_PATTERN = re.compile(
    r"\s+(MRT|LRT)\s+STATION$", re.IGNORECASE
)

_DATA_GOV_BASE_URL = "https://api-open.data.gov.sg/v1/public/api/datasets"
_POLL_MAX_ATTEMPTS = 10
_POLL_INTERVAL_SECONDS = 3.0
_DATA_GOV_TIMEOUT_SECONDS = 60.0
_DATA_GOV_SUPERMARKET_DATASET_ID = "d_cac2c32f01960a3ad7202a99c27268a0"
_DATA_GOV_SPORTS_FACILITY_DATASET_ID = "d_2cfb0867cdeb2b7303068995699dc33b"
_DATA_GOV_POLICE_STATION_DATASET_ID = "d_83525629a0051cffb0d3979b1cbfea96"
_DATA_GOV_SCHOOL_DATASET_ID = "d_688b934f82c1059ed0a6993d2a829089"
_DATA_GOV_PRESCHOOL_DATASET_ID = "d_61eefab99958fd70e6aab17320a71f1c"
_DATA_GOV_CHILDCARE_DATASET_ID = "d_5d668e3f544335f8028f546827b773b4"
_NON_COORDINATE_GEOCODE_DATASET_KEYS_BY_DATA_GOV_ID: dict[str, str] = {
    _DATA_GOV_SCHOOL_DATASET_ID: "school",
    _DATA_GOV_PRESCHOOL_DATASET_ID: "preschool",
    _DATA_GOV_CHILDCARE_DATASET_ID: "childcare",
}
_NON_COORDINATE_GEOCODE_ID_ALIASES: dict[str, tuple[str, ...]] = {
    "school": ("school_code", "id", "external_id"),
    "preschool": ("centre_code", "preschool_code", "school_code", "id", "external_id"),
    "childcare": ("centre_code", "childcare_code", "id", "external_id"),
}
_NON_COORDINATE_GEOCODE_NAME_ALIASES: dict[str, tuple[str, ...]] = {
    "school": ("school_name", "name", "school"),
    "preschool": ("preschool_name", "centre_name", "school_name", "name"),
    "childcare": ("childcare_name", "centre_name", "name"),
}
_NON_COORDINATE_GEOCODE_ADDRESS_ALIASES: tuple[str, ...] = (
    "address",
    "full_address",
    "address_line_1",
    "address_line1",
    "addressline1",
    "addressline",
    "mailing_address",
    "building_name",
    "blk_no",
    "block_no",
    "block",
    "street_name",
    "road_name",
)
_NON_COORDINATE_GEOCODE_POSTAL_ALIASES: tuple[str, ...] = (
    "postal_code",
    "postalcode",
    "postcode",
    "postal",
    "zip",
)
_EDUCATION_ID_SANITIZE_PATTERN = re.compile(r"[^a-z0-9]+")
_DIGIT_PATTERN = re.compile(r"\d")
_SUPERMARKET_DESCRIPTION_ROW_PATTERN = re.compile(
    r"<th[^>]*>\s*(?P<key>[^<]+?)\s*</th>\s*<td[^>]*>\s*(?P<value>.*?)\s*</td>",
    re.IGNORECASE | re.DOTALL,
)
_HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
_KML_PLACEHOLDER_PATTERN = re.compile(r"^kml_\d+$", re.IGNORECASE)
_WHITESPACE_PATTERN = re.compile(r"\s+")
_SPORTS_FACILITY_SUBTYPE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("archery_range", ("archery",)),
    ("athletics_track", ("athletics",)),
    ("badminton_court", ("badminton",)),
    ("basketball_court", ("basketball",)),
    ("bowling_alley", ("bowling alley",)),
    ("bowling_green", ("bowling green",)),
    ("climbing_wall", ("climbing", "wall climbing")),
    ("cricket_field", ("cricket",)),
    ("croquet_court", ("croquet",)),
    ("cue_sports", ("cue sport", "billiard", "snooker",)),
    ("cycling_track", ("cycling",)),
    ("equestrian", ("equestrian",)),
    ("esports_venue", ("e-sport", "esport",)),
    ("floorball_court", ("floorball",)),
    ("football_field", ("football", "soccer field")),
    ("futsal_court", ("futsal", "street soccer",)),
    ("gateball_court", ("gateball",)),
    ("golf", ("golf",)),
    ("gymnasium", ("gymnasium", "gym", "fitness", "pilates", "yoga", "crossfit")),
    ("handball_court", ("handball",)),
    ("hockey_field", ("hockey",)),
    ("ice_skating_rink", ("ice skating",)),
    ("inline_skating_rink", ("inline skating",)),
    ("jogging_track", ("jogging",)),
    ("multi_purpose_hall", ("multi-purpose", "multi purpose", "multipurpose")),
    ("netball_court", ("netball",)),
    ("padel_court", ("padel",)),
    ("paintball_field", ("paintball",)),
    ("petanque_court", ("petanque", "pétanque")),
    ("pickleball_court", ("pickleball",)),
    ("rugby_field", ("rugby",)),
    ("sepak_takraw_court", ("sepak takraw",)),
    ("shooting_range", ("shooting",)),
    ("skate_park", ("skate park", "adventure skate", "extreme")),
    ("ski_slope", ("ski",)),
    ("softball_baseball_field", ("softball", "baseball",)),
    ("sports_hall", ("sports hall", "sport hall")),
    ("squash_court", ("squash",)),
    ("stadium", ("stadium",)),
    ("studio", ("studio", "dance", "martial art", "boxing", "kickboxing", "dojo")),
    ("swimming_pool", ("swimming pool", "swimming", "pool")),
    ("table_tennis", ("table tennis",)),
    ("tchoukball_court", ("tchoukball",)),
    ("team_challenge", ("team challenge",)),
    ("tennis_court", ("tennis",)),
    ("volleyball_court", ("volleyball",)),
    ("water_soccer", ("water soccer",)),
    ("water_sports", ("water sport",)),
)
_SPORTS_ID_SANITIZE_PATTERN = re.compile(r"[^a-z0-9]+")
_POLICE_ID_SANITIZE_PATTERN = re.compile(r"[^a-z0-9]+")

LTA_DATAMALL_BASE_URL = "https://datamall2.mytransport.sg/ltaodataservice/"
_LTA_DATAMALL_PAGE_SIZE = 500
_LTA_DATAMALL_TIMEOUT_SECONDS = 60.0
_LTA_DATAMALL_MIN_REQUEST_INTERVAL_SECONDS = 1.0

ONEMAP_THEMES_BASE_URL = "https://www.onemap.gov.sg/api/public/themesvc"
_ONEMAP_THEMES_TIMEOUT_SECONDS = 60.0
_WIKIPEDIA_TIMEOUT_SECONDS = 60.0
_WIKIPEDIA_USER_AGENT = "PropertyAgent/1.0 (https://github.com/Tzeusy/sg-property-map)"
_WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
_WIKIPEDIA_REFERENCE_PATTERN = re.compile(r"\[[^\]]+\]")
_WIKIPEDIA_REF_TAG_PATTERN = re.compile(r"<ref[^>]*>.*?</ref>", re.DOTALL)
_WIKIPEDIA_REF_SELFCLOSE_PATTERN = re.compile(r"<ref[^/]*/\s*>")
_WIKIPEDIA_TEMPLATE_PATTERN = re.compile(r"\{\{[^}]*\}\}")
_WIKIPEDIA_HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
_MALL_ID_SANITIZE_PATTERN = re.compile(r"[^a-z0-9]+")
_HOSPITAL_ID_SANITIZE_PATTERN = re.compile(r"[^a-z0-9]+")
_WIKIPEDIA_GEOCODE_MIN_COVERAGE = 0.6
_WIKIPEDIA_GEOCODE_RETRY_DELAYS_SECONDS: tuple[float, ...] = (2.0, 5.0)
_WIKIPEDIA_GEOCODE_MAX_PASSES = 1 + len(_WIKIPEDIA_GEOCODE_RETRY_DELAYS_SECONDS)
_NON_COORDINATE_GEOCODE_MAX_PASSES = 3
_NON_COORDINATE_GEOCODE_BACKOFF_BASE_SECONDS = 1.0
_NON_COORDINATE_GEOCODE_BACKOFF_CAP_SECONDS = 60.0
_WIKILINK_PATTERN = re.compile(r"\[\[(?:[^|\]]+\|)?([^\]]+)\]\]")
# Matches the first cell of a wikitable row that starts with "|[[...]]".
# The hospital list Wikipedia page organises operational hospitals in
# sortable wikitables rather than bullet lists, so we must also scan
# table-cell lines.  Only the *Name* column (first cell per row) is
# interesting; subsequent cells hold numeric or free-text metadata.
_WIKITABLE_CELL_WIKILINK_PATTERN = re.compile(
    r"^\|(?!\})\s*\[\[(?:[^|\]]+\|)?([^\]]+)\]\]"
)
# Extra keywords that identify medical institutions whose names may not
# contain the word "hospital" (e.g. "Institute of Mental Health",
# "Thomson Medical Centre").
_HOSPITAL_EXTRA_KEYWORDS: frozenset[str] = frozenset(
    {"medical centre", "medical center", "mental health"}
)


@dataclass(slots=True, frozen=True)
class GeoSourceDefinition:
    """Source definition for one adapter-backed dataset input."""

    source_name: str
    adapter: str
    extraction_method: str
    path: Path | None = None
    dataset_id: str | None = None
    # A few invented rows for offline runs, which must never stand in for real data.
    sample: bool = False


@dataclass(slots=True, frozen=True)
class DatasetSourcePolicy:
    """Primary + fallback source policy for one geodata dataset."""

    dataset_key: str
    primary: GeoSourceDefinition
    fallbacks: tuple[GeoSourceDefinition, ...]


def load_geodata_source_policies(config_path: Path | None = None) -> dict[str, DatasetSourcePolicy]:
    """Load and validate geodata source policies from YAML config."""
    path = config_path or _DEFAULT_CONFIG_PATH
    if not path.exists():
        msg = f"Geodata source config not found: {path}"
        raise ValueError(msg)

    raw = yaml.safe_load(path.read_text()) or {}
    datasets = raw.get("datasets")
    if not isinstance(datasets, dict):
        msg = f"Invalid geodata source config format in {path}: missing 'datasets' mapping"
        raise ValueError(msg)

    missing = [key for key in GEO_DATASET_KEYS if key not in datasets]
    if missing:
        msg = f"Geodata source config is missing required datasets: {', '.join(missing)}"
        raise ValueError(msg)

    policies: dict[str, DatasetSourcePolicy] = {}
    for dataset_key in GEO_DATASET_KEYS:
        dataset_raw = datasets[dataset_key]
        if not isinstance(dataset_raw, dict):
            msg = f"Dataset '{dataset_key}' must be a mapping"
            raise ValueError(msg)

        primary_raw = dataset_raw.get("primary")
        if not isinstance(primary_raw, dict):
            msg = f"Dataset '{dataset_key}' is missing 'primary' source configuration"
            raise ValueError(msg)

        primary = _parse_source_definition(dataset_key, primary_raw)
        fallback_raw = dataset_raw.get("fallbacks") or []
        if not isinstance(fallback_raw, list):
            msg = f"Dataset '{dataset_key}' fallbacks must be a list"
            raise ValueError(msg)

        fallbacks = tuple(_parse_source_definition(dataset_key, item) for item in fallback_raw)
        policies[dataset_key] = DatasetSourcePolicy(
            dataset_key=dataset_key,
            primary=primary,
            fallbacks=fallbacks,
        )

    return policies


def load_source_payload(source: GeoSourceDefinition) -> dict[str, Any] | list[dict[str, Any]]:
    """Load a payload for a fixture_json or shapefile source definition (sync).

    For async-capable loading that also supports ``data_gov_sg_api``, use
    :func:`load_source_payload_async`.
    """
    if source.extraction_method == "fixture_json":
        return _load_fixture_payload(source)
    if source.extraction_method == "shapefile":
        return _load_shapefile_payload(source)
    msg = (
        f"Unsupported extraction method '{source.extraction_method}' for source "
        f"'{source.source_name}' (use load_source_payload_async for API sources)"
    )
    raise ValueError(msg)


async def load_source_payload_async(
    source: GeoSourceDefinition,
    *,
    api_key: str = "",
    session: AsyncSession | None = None,
    load_report: dict[str, Any] | None = None,
) -> dict[str, Any] | list[dict[str, Any]]:
    """Load a payload for a source definition, supporting both fixture and API sources."""
    if source.extraction_method == "fixture_json":
        return _load_fixture_payload(source)
    if source.extraction_method == "data_gov_sg_api":
        return await _fetch_data_gov_sg_payload(
            source,
            api_key=api_key,
            session=session,
            load_report=load_report,
        )
    if source.extraction_method == "lta_datamall_api":
        return await _fetch_lta_datamall_payload(source, api_key=api_key)
    if source.extraction_method == "onemap_themes_api":
        return await _fetch_onemap_themes_payload(source, api_key=api_key)
    if source.extraction_method == "wikipedia_shopping_malls":
        return await _fetch_wikipedia_shopping_malls_payload(
            source,
            session=session,
            load_report=load_report,
        )
    if source.extraction_method == "wikipedia_hospitals":
        return await _fetch_wikipedia_hospitals_payload(
            source,
            session=session,
            load_report=load_report,
        )
    if source.extraction_method == "shapefile":
        return _load_shapefile_payload(source)
    if source.extraction_method == "basemap_places":
        from main.geodata.basemap_places import load_places

        assert source.path is not None
        return await asyncio.to_thread(load_places, source.path, source.adapter)
    msg = (
        f"Unsupported extraction method '{source.extraction_method}' for source "
        f"'{source.source_name}'"
    )
    raise ValueError(msg)


def _load_fixture_payload(
    source: GeoSourceDefinition,
) -> dict[str, Any] | list[dict[str, Any]]:
    """Load a JSON payload from a local fixture file."""
    if source.path is None:
        msg = f"fixture_json source '{source.source_name}' has no path configured"
        raise ValueError(msg)
    if not source.path.exists():
        msg = f"Payload fixture for source '{source.source_name}' not found: {source.path}"
        raise ValueError(msg)

    data = json.loads(source.path.read_text())
    if not isinstance(data, (dict, list)):
        msg = f"Payload for source '{source.source_name}' must decode to an object or array"
        raise ValueError(msg)
    return data


def _normalize_station_name(stn_nam_de: str) -> str:
    """Normalize a shapefile stn_nam_de value to a canonical lookup key.

    Strips the trailing " MRT STATION" / " LRT STATION" suffix, normalises
    Unicode to NFC, and title-cases the result so it can be matched against
    station names in station_code_lookup.json.

    Examples::

        "ADMIRALTY MRT STATION"  → "Admiralty"
        "DHOBY GHAUT MRT STATION" → "Dhoby Ghaut"
        "ONE-NORTH MRT STATION"  → "One-North"
        "BAKAU LRT STATION"      → "Bakau"
    """
    stripped = _STATION_SUFFIX_PATTERN.sub("", stn_nam_de.strip())
    normalized = unicodedata.normalize("NFC", stripped)
    # Title-case each word, preserving hyphens.
    # Process each hyphen-separated segment with str.title() so that every
    # word within a segment is capitalised (e.g. "DHOBY GHAUT" → "Dhoby Ghaut").
    return "-".join(part.title() for part in normalized.split("-"))


def _load_station_code_lookup(
    lookup_path: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Return a name→station-entry mapping from station_code_lookup.json.

    Each value is the full station dict (``name``, ``codes``, ``lat``,
    ``lon``, ``lifecycle_state``).  Names are normalised with
    :func:`_normalize_station_name` so they match the values produced from
    shapefile ``stn_nam_de`` fields.
    """
    path = lookup_path or _STATION_CODE_LOOKUP_PATH
    if not path.exists():
        logger.warning(
            "station_code_lookup_not_found",
            path=str(path),
        )
        return {}

    data: dict[str, Any] = json.loads(path.read_text())
    stations: list[dict[str, Any]] = data.get("stations") or []

    lookup: dict[str, dict[str, Any]] = {}
    for station in stations:
        canonical_name: str = station.get("name") or ""
        # Build a normalized key for matching against stn_nam_de-derived names.
        # Use title() on each hyphen-separated segment to match the output of
        # _normalize_station_name (e.g. "one-north" → "One-North",
        # "Dhoby Ghaut" → "Dhoby Ghaut").
        norm_key = "-".join(part.title() for part in canonical_name.split("-"))
        lookup[norm_key] = station
    return lookup


def _enrich_train_station_shapefile_rows(
    rows: list[dict[str, Any]],
    *,
    source_name: str,
    lookup_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Enrich shapefile rows with MRT/LRT station codes from the code lookup.

    After the raw shapefile rows are loaded this function:

    1. Deduplicates rows by ``stn_nam_de`` (averaging lat/lon for stations
       with multiple polygon footprints in the shapefile).
    2. Normalizes each station name and looks it up in
       ``station_code_lookup.json``.
    3. For each matched station, expands the row into one record per station
       code (interchange stations get one record per line code), each carrying
       a ``stn_code`` field set to the individual code.
    4. For shapefile entries that have no match in the lookup (depots,
       non-passenger facilities), the original row is kept as-is without a
       ``stn_code`` field so the adapter can still process it via its
       ``stn_nam_de`` alias.

    The expanded records use the ``stn_code`` value as the primary key so
    queries like ``find NS27`` work against the amenities table.
    """
    name_lookup = _load_station_code_lookup(lookup_path)

    # --- Step 1: deduplicate by stn_nam_de, averaging lat/lon ---
    # Rows without stn_nam_de are kept as-is (no deduplication possible).
    seen: dict[str, dict[str, Any]] = {}
    lat_sums: dict[str, float] = {}
    lon_sums: dict[str, float] = {}
    counts: dict[str, int] = {}
    no_name_rows: list[dict[str, Any]] = []

    for row in rows:
        key: str = str(row.get("stn_nam_de") or "").strip()
        if not key:
            no_name_rows.append(row)
            continue
        if key not in seen:
            seen[key] = dict(row)
            lat_sums[key] = 0.0
            lon_sums[key] = 0.0
            counts[key] = 0
        lat_val = row.get("lat")
        lon_val = row.get("lon")
        if lat_val is not None and lon_val is not None:
            lat_sums[key] += float(lat_val)
            lon_sums[key] += float(lon_val)
            counts[key] += 1

    deduped: list[dict[str, Any]] = []
    for key, representative in seen.items():
        n = counts[key]
        merged = dict(representative)
        if n > 0:
            merged["lat"] = round(lat_sums[key] / n, 6)
            merged["lon"] = round(lon_sums[key] / n, 6)
        else:
            # No valid coordinates found — preserve original (potentially None) values.
            merged["lat"] = representative.get("lat")
            merged["lon"] = representative.get("lon")
        deduped.append(merged)
    # Append rows that had no stn_nam_de without modification.
    deduped.extend(no_name_rows)

    # --- Step 2 & 3: enrich with station codes, expand interchange stations ---
    enriched: list[dict[str, Any]] = []
    unmatched_count = 0

    for row in deduped:
        stn_nam_de: str = str(row.get("stn_nam_de") or "").strip()
        norm_name = _normalize_station_name(stn_nam_de)
        station_entry = name_lookup.get(norm_name)

        if station_entry is None:
            # No match — keep the original row without a stn_code so the
            # adapter falls back to stn_nam_de as the external_id.
            enriched.append(row)
            unmatched_count += 1
            continue

        codes: list[str] = station_entry.get("codes") or []
        lookup_lat: float | None = station_entry.get("lat")
        lookup_lon: float | None = station_entry.get("lon")
        lifecycle_state: str = station_entry.get("lifecycle_state") or "operational"

        # Use the lookup coordinates when available (more accurate than
        # the shapefile centroid), falling back to the shapefile lat/lon.
        raw_lat: float | None = lookup_lat if lookup_lat is not None else row.get("lat")
        raw_lon: float | None = lookup_lon if lookup_lon is not None else row.get("lon")

        if raw_lat is None or raw_lon is None:
            logger.warning(
                "train_station_missing_coords",
                source_name=source_name,
                stn_nam_de=stn_nam_de,
                reason="Skipping station enrichment: no coordinates in lookup or shapefile.",
            )
            enriched.append(row)
            unmatched_count += 1
            continue

        final_lat: float = raw_lat
        final_lon: float = raw_lon

        for code in codes:
            code_row: dict[str, Any] = dict(row)
            code_row["stn_code"] = code
            code_row["lat"] = final_lat
            code_row["lon"] = final_lon
            code_row["lifecycle_state"] = lifecycle_state
            # Also expose the canonical lookup name for downstream consumers.
            code_row["station_name"] = station_entry.get("name") or norm_name
            enriched.append(code_row)

    logger.info(
        "train_station_shapefile_enriched",
        source_name=source_name,
        deduped_count=len(deduped),
        enriched_count=len(enriched),
        unmatched_count=unmatched_count,
    )
    return enriched


def _load_shapefile_payload(source: GeoSourceDefinition) -> list[dict[str, Any]]:
    """Load an ESRI shapefile and reproject SVY21 (EPSG:3414) → WGS84 (EPSG:4326).

    Reads the .shp/.dbf pair at ``source.path``, reprojects all coordinates,
    and returns a list of row dicts with lowercased .dbf field names plus
    computed ``lat`` and ``lon`` keys.

    - Polygon geometries: centroid is computed as the average of the exterior
      ring vertices and used as the representative lat/lon.
    - Point geometries: the point coordinates are used directly.

    For ``train_station`` adapter sources, station code enrichment is applied
    after loading: rows are deduplicated by ``stn_nam_de``, matched against
    ``station_code_lookup.json``, and expanded to one record per station code
    so interchange stations (e.g. Dhoby Ghaut) yield separate amenity records
    for each line code (NS24, NE6, CC1).
    """
    import shapefile  # pyshp
    from pyproj import Transformer

    if source.path is None:
        msg = f"shapefile source '{source.source_name}' has no path configured"
        raise ValueError(msg)
    if not source.path.exists():
        msg = f"Shapefile for source '{source.source_name}' not found: {source.path}"
        raise ValueError(msg)

    # always_xy=True ensures (easting, northing) → (lon, lat) ordering
    transformer = Transformer.from_crs("EPSG:3414", "EPSG:4326", always_xy=True)

    rows: list[dict[str, Any]] = []
    with shapefile.Reader(str(source.path)) as sf:
        field_names = [f[0].lower() for f in sf.fields[1:]]  # skip DeletionFlag

        for shape_record in sf.iterShapeRecords():
            record = shape_record.record
            shape = shape_record.shape

            row: dict[str, Any] = dict(
                zip(field_names, record, strict=True)  # type: ignore[arg-type]
            )

            shape_type: int = shape.shapeType  # type: ignore[union-attr]
            # shapeType 1 = Point, 5 = Polygon (and their Multi variants: 8, 15, 18, 25, 28)
            if shape_type in (1, 11, 21):  # Point / PointZ / PointM
                pt = shape.points[0]  # type: ignore[union-attr]
                x, y = float(pt[0]), float(pt[1])
                lon, lat = transformer.transform(x, y)
                row["lat"] = lat
                row["lon"] = lon
            elif shape_type in (5, 15, 25):  # Polygon / PolygonZ / PolygonM
                # Compute centroid as average of exterior ring (all parts[0] vertices)
                points: list[Any] = shape.points  # type: ignore[union-attr]
                if not points:
                    logger.warning(
                        "shapefile_empty_polygon",
                        source_name=source.source_name,
                    )
                    row["lat"] = None
                    row["lon"] = None
                else:
                    xs = [float(p[0]) for p in points]
                    ys = [float(p[1]) for p in points]
                    cx = sum(xs) / len(xs)
                    cy = sum(ys) / len(ys)
                    lon, lat = transformer.transform(cx, cy)
                    row["lat"] = lat
                    row["lon"] = lon
            else:
                logger.warning(
                    "shapefile_unsupported_shape_type",
                    source_name=source.source_name,
                    shape_type=shape_type,
                )
                row["lat"] = None
                row["lon"] = None

            rows.append(row)

    logger.info(
        "shapefile_load_complete",
        source_name=source.source_name,
        record_count=len(rows),
        path=str(source.path),
    )

    # Apply station code enrichment for train_station sources.
    if source.adapter == "train_station":
        rows = _enrich_train_station_shapefile_rows(
            rows,
            source_name=source.source_name,
        )

    return rows


async def _fetch_data_gov_sg_payload(
    source: GeoSourceDefinition,
    *,
    api_key: str = "",
    session: AsyncSession | None = None,
    load_report: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Fetch dataset records from the data.gov.sg API.

    Uses the initiate-download / poll-download flow, then parses the downloaded
    file (GeoJSON or CSV) into a list of row dicts.
    """
    if not source.dataset_id:
        msg = f"data_gov_sg_api source '{source.source_name}' requires a dataset_id"
        raise ValueError(msg)
    if not api_key:
        msg = (
            f"data_gov_sg_api source '{source.source_name}' requires DATA_GOV_SG_API_KEY "
            "to be configured (set it via the user profile or environment)"
        )
        raise ValueError(msg)

    headers: dict[str, str] = {"x-api-key": api_key}

    dataset_id = source.dataset_id

    async with httpx.AsyncClient(timeout=_DATA_GOV_TIMEOUT_SECONDS) as client:
        # 1. Initiate download
        init_url = f"{_DATA_GOV_BASE_URL}/{dataset_id}/initiate-download"
        resp = await client.get(init_url, headers=headers)
        resp.raise_for_status()
        body = resp.json()

        download_url: str | None = (body.get("data") or {}).get("url")

        # 2. Poll until download URL is ready
        if not download_url:
            poll_url = f"{_DATA_GOV_BASE_URL}/{dataset_id}/poll-download"
            for attempt in range(1, _POLL_MAX_ATTEMPTS + 1):
                await asyncio.sleep(_POLL_INTERVAL_SECONDS)
                resp = await client.get(poll_url, headers=headers)
                resp.raise_for_status()
                body = resp.json()
                download_url = (body.get("data") or {}).get("url")
                if download_url:
                    break
                logger.debug(
                    "geodata_poll_waiting",
                    dataset_id=dataset_id,
                    attempt=attempt,
                    max_attempts=_POLL_MAX_ATTEMPTS,
                )

        if not download_url:
            msg = (
                f"data.gov.sg download not ready after {_POLL_MAX_ATTEMPTS} polls "
                f"for dataset {dataset_id}"
            )
            raise TimeoutError(msg)

        # 3. Download the file
        resp = await client.get(download_url)
        resp.raise_for_status()
        content = resp.text

    # 4. Parse response — detect GeoJSON vs CSV
    rows = _parse_data_gov_response(content, dataset_id=dataset_id)
    rows = await _normalize_non_coordinate_data_gov_rows(
        source=source,
        dataset_id=dataset_id,
        rows=rows,
        session=session,
        load_report=load_report,
    )

    if not rows:
        msg = f"data.gov.sg dataset {dataset_id} returned 0 records"
        raise ValueError(msg)

    logger.info(
        "geodata_api_fetch_complete",
        source_name=source.source_name,
        dataset_id=dataset_id,
        record_count=len(rows),
    )
    return rows


async def _normalize_non_coordinate_data_gov_rows(
    *,
    source: GeoSourceDefinition,
    dataset_id: str,
    rows: list[dict[str, Any]],
    session: AsyncSession | None,
    load_report: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    dataset_key = _NON_COORDINATE_GEOCODE_DATASET_KEYS_BY_DATA_GOV_ID.get(dataset_id)
    if dataset_key is None:
        return rows
    if session is None:
        msg = (
            f"data_gov_sg_api source '{source.source_name}' ({dataset_key}) "
            "requires an AsyncSession for geocoding cache access"
        )
        raise ValueError(msg)

    normalized_rows = [
        _normalize_non_coordinate_data_gov_row(raw_row, dataset_key=dataset_key) for raw_row in rows
    ]

    geocoder = create_geocoding_service()
    passes_executed = 0
    try:
        for pass_index in range(_NON_COORDINATE_GEOCODE_MAX_PASSES):
            pending_indexes = [
                index
                for index, row in enumerate(normalized_rows)
                if (
                    _coerce_float_or_none(row.get("lat")) is None
                    or _coerce_float_or_none(row.get("lon")) is None
                )
                and bool(row.get("_geocode_queries"))
            ]
            if not pending_indexes:
                break
            passes_executed = pass_index + 1
            if pass_index > 0:
                delay = _compute_non_coordinate_geocode_retry_delay(pass_index=pass_index)
                logger.info(
                    "non_coordinate_dataset_geocode_retry",
                    source_name=source.source_name,
                    dataset_key=dataset_key,
                    pass_index=pass_index,
                    delay_seconds=round(delay, 3),
                    unresolved_count=len(pending_indexes),
                )
                await asyncio.sleep(delay)

            for index in pending_indexes:
                row = normalized_rows[index]
                resolution = await _resolve_non_coordinate_row_geocode(
                    geocoder=geocoder,
                    session=session,
                    project=str(row.get("_geocode_project", "")).strip() or None,
                    queries=tuple(row.get("_geocode_queries") or ()),
                )
                if resolution is None:
                    continue
                row["lat"], row["lon"] = resolution
    finally:
        await geocoder.close()

    resolved_rows: list[dict[str, Any]] = []
    unresolved_names: list[str] = []
    for row in normalized_rows:
        lat = _coerce_float_or_none(row.get("lat"))
        lon = _coerce_float_or_none(row.get("lon"))
        if lat is None or lon is None:
            row["lifecycle_state"] = "degraded"
            unresolved_names.append(str(row.get("name", "")).strip() or "unknown")
            continue

        row["lat"] = lat
        row["lon"] = lon
        row.pop("_geocode_queries", None)
        row.pop("_geocode_project", None)
        resolved_rows.append(row)

    if load_report is not None:
        load_report[f"{dataset_key}_geocoding"] = {
            "input_count": len(rows),
            "geocoded_count": len(resolved_rows),
            "retry_passes": passes_executed,
            "unresolved_names": unresolved_names,
            "status": "degraded" if unresolved_names else "success",
        }

    if unresolved_names:
        logger.warning(
            "non_coordinate_dataset_partial_geocode",
            source_name=source.source_name,
            dataset_key=dataset_key,
            input_count=len(rows),
            geocoded_count=len(resolved_rows),
            unresolved_count=len(unresolved_names),
            unresolved_names=unresolved_names,
            retry_passes=passes_executed,
        )

    return resolved_rows


def _normalize_non_coordinate_data_gov_row(
    row: dict[str, Any],
    *,
    dataset_key: str,
) -> dict[str, Any]:
    normalized = dict(row)

    name_value = _first_non_blank_value_case_insensitive(
        row,
        _NON_COORDINATE_GEOCODE_NAME_ALIASES[dataset_key],
    )
    explicit_id = _first_non_blank_value_case_insensitive(
        row,
        _NON_COORDINATE_GEOCODE_ID_ALIASES[dataset_key],
    )
    postal_code = _normalize_postal_code(
        _first_non_blank_value_case_insensitive(row, _NON_COORDINATE_GEOCODE_POSTAL_ALIASES)
    )

    resolved_name = str(name_value).strip() if name_value is not None else ""
    if not resolved_name and explicit_id is not None:
        resolved_name = str(explicit_id).strip()
    if not resolved_name:
        resolved_name = f"Unknown {dataset_key.title()}"

    normalized["name"] = resolved_name
    normalized["external_id"] = _build_education_external_id(
        dataset_key=dataset_key,
        explicit_id=explicit_id,
        name=resolved_name,
        postal_code=postal_code,
    )

    lifecycle_value = _first_non_blank_value_case_insensitive(
        row,
        ("lifecycle_state", "status"),
    )
    normalized["lifecycle_state"] = (
        str(lifecycle_value).strip() if lifecycle_value is not None else "operational"
    )

    lat_value = _first_non_blank_value_case_insensitive(
        row,
        ("lat", "latitude"),
    )
    lon_value = _first_non_blank_value_case_insensitive(
        row,
        ("lon", "lng", "longitude"),
    )
    lat = _coerce_float_or_none(lat_value)
    lon = _coerce_float_or_none(lon_value)
    if lat is not None and lon is not None:
        normalized["lat"] = lat
        normalized["lon"] = lon

    primary_address = _first_non_blank_value_case_insensitive(
        row,
        _NON_COORDINATE_GEOCODE_ADDRESS_ALIASES,
    )
    block_value = _first_non_blank_value_case_insensitive(row, ("blk_no", "block_no", "block"))
    street_value = _first_non_blank_value_case_insensitive(
        row, ("street_name", "road_name", "street")
    )
    building_value = _first_non_blank_value_case_insensitive(
        row, ("building_name", "building")
    )

    if primary_address is not None:
        address_text = " ".join(str(primary_address).split()).strip()
    else:
        address_parts = [
            value
            for value in (
                block_value,
                street_value,
                building_value,
            )
            if not _is_blank_text_value(value)
        ]
        address_text = " ".join(" ".join(str(part).split()) for part in address_parts).strip()

    normalized["_geocode_project"] = resolved_name
    normalized["_geocode_queries"] = _build_non_coordinate_geocode_queries(
        name=resolved_name,
        address=address_text or None,
        postal_code=postal_code,
    )

    # Extract school subtype from MOE mainlevel_code.
    if dataset_key == "school":
        normalized["_school_subtype"] = _map_school_mainlevel_code(
            _first_non_blank_value_case_insensitive(
                row, ("mainlevel_code", "main_level_code", "mainlevel"),
            )
        )

    return normalized


def _build_non_coordinate_geocode_queries(
    *,
    name: str | None,
    address: str | None,
    postal_code: str | None,
) -> tuple[str, ...]:
    query_candidates: list[str] = []
    if name and address and postal_code:
        query_candidates.append(f"{name}, {address}, Singapore {postal_code}")
    if address and postal_code:
        query_candidates.append(f"{address}, Singapore {postal_code}")
    if name and postal_code:
        query_candidates.append(f"{name}, Singapore {postal_code}")
    if address:
        query_candidates.append(f"{address}, Singapore")
    if postal_code:
        query_candidates.append(f"Singapore {postal_code}")
    if name:
        query_candidates.append(f"{name}, Singapore")

    deduped: list[str] = []
    seen: set[str] = set()
    for query in query_candidates:
        normalized = " ".join(str(query).split()).strip()
        if not normalized:
            continue
        key = normalized.casefold()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(normalized)
    return tuple(deduped)


async def _resolve_non_coordinate_row_geocode(
    *,
    geocoder: Any,
    session: AsyncSession,
    project: str | None,
    queries: tuple[str, ...],
) -> tuple[float, float] | None:
    for query in queries:
        result = await geocoder.resolve(
            session,
            project=project,
            address=query,
        )
        if result is None:
            continue
        lat = _coerce_float_or_none(getattr(result, "lat", None))
        lon = _coerce_float_or_none(getattr(result, "lon", None))
        if lat is None or lon is None:
            continue
        return (lat, lon)
    return None


_SCHOOL_MAINLEVEL_MAP: dict[str, str] = {
    "primary": "primary_school",
    "secondary": "secondary_school",
    "junior college": "junior_college",
}


def _map_school_mainlevel_code(raw_value: Any) -> str:
    """Map MOE ``mainlevel_code`` to a school subtype code.

    MOE uses values like ``"PRIMARY"``, ``"SECONDARY (S1-S5)"``,
    ``"JUNIOR COLLEGE"``, ``"MIXED LEVEL (P1-S4)"``, etc.  We match
    on the prefix before any parenthetical qualifier.
    """
    if raw_value is None or _is_blank_text_value(raw_value):
        return "mixed_level"
    normalised = str(raw_value).strip().lower()
    for prefix, subtype in _SCHOOL_MAINLEVEL_MAP.items():
        if normalised == prefix or normalised.startswith(prefix + " "):
            return subtype
    return "mixed_level"


def _build_education_external_id(
    *,
    dataset_key: str,
    explicit_id: Any,
    name: str,
    postal_code: str | None,
) -> str:
    if not _is_blank_text_value(explicit_id):
        return str(explicit_id).strip()

    name_slug = _EDUCATION_ID_SANITIZE_PATTERN.sub("-", name.casefold()).strip("-")
    if not name_slug:
        name_slug = "unknown"
    return f"{dataset_key}:{name_slug}|{postal_code or 'na'}"


def _normalize_postal_code(value: Any) -> str | None:
    if _is_blank_text_value(value):
        return None
    compact = "".join(ch for ch in str(value) if _DIGIT_PATTERN.fullmatch(ch))
    if compact:
        return compact
    text = " ".join(str(value).split()).strip()
    return text or None


def _coerce_float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _compute_non_coordinate_geocode_retry_delay(*, pass_index: int) -> float:
    delay = min(
        _NON_COORDINATE_GEOCODE_BACKOFF_BASE_SECONDS * (2 ** (pass_index - 1)),
        _NON_COORDINATE_GEOCODE_BACKOFF_CAP_SECONDS,
    )
    delay += random.uniform(0.0, 1.0)
    return delay


async def _fetch_lta_datamall_payload(
    source: GeoSourceDefinition,
    *,
    api_key: str = "",
) -> list[dict[str, Any]]:
    """Fetch all records from an LTA DataMall OData endpoint with automatic pagination.

    Paginates using the ``$skip`` query parameter: starts at 0, increments by
    :data:`_LTA_DATAMALL_PAGE_SIZE` per page, and stops when the ``value`` array
    in the response is empty.  All PascalCase field names are returned as-is;
    normalization (lowercasing etc.) is deferred to the adapter layer.
    """
    if not source.dataset_id:
        msg = f"lta_datamall_api source '{source.source_name}' requires a dataset_id"
        raise ValueError(msg)
    if not api_key:
        msg = (
            f"lta_datamall_api source '{source.source_name}' requires LTA_DATAMALL_API_KEY "
            "to be configured (set it via the user profile or environment)"
        )
        raise ValueError(msg)

    endpoint = source.dataset_id
    url = f"{LTA_DATAMALL_BASE_URL}{endpoint}"
    headers: dict[str, str] = {"AccountKey": api_key}

    all_records: list[dict[str, Any]] = []
    skip = 0
    last_request_started_at: float | None = None

    async with httpx.AsyncClient(timeout=_LTA_DATAMALL_TIMEOUT_SECONDS) as client:
        loop = asyncio.get_running_loop()
        while True:
            if (
                last_request_started_at is not None
                and _LTA_DATAMALL_MIN_REQUEST_INTERVAL_SECONDS > 0
            ):
                elapsed = loop.time() - last_request_started_at
                delay = _LTA_DATAMALL_MIN_REQUEST_INTERVAL_SECONDS - elapsed
                if delay > 0:
                    await asyncio.sleep(delay)

            last_request_started_at = loop.time()
            resp = await client.get(url, headers=headers, params={"$skip": skip})
            resp.raise_for_status()
            body = resp.json()
            page_records: list[dict[str, Any]] = body.get("value") or []

            if not page_records:
                break

            all_records.extend(page_records)
            skip += _LTA_DATAMALL_PAGE_SIZE

            logger.debug(
                "lta_datamall_page_fetched",
                source_name=source.source_name,
                dataset_id=endpoint,
                skip=skip,
                page_size=len(page_records),
                total_so_far=len(all_records),
            )

    logger.info(
        "lta_datamall_fetch_complete",
        source_name=source.source_name,
        dataset_id=endpoint,
        record_count=len(all_records),
    )
    return all_records


async def _fetch_onemap_themes_payload(
    source: GeoSourceDefinition,
    *,
    api_key: str = "",
) -> list[dict[str, Any]]:
    """Fetch and normalize records from the OneMap Themes API."""
    if not source.dataset_id:
        msg = f"onemap_themes_api source '{source.source_name}' requires a dataset_id"
        raise ValueError(msg)
    token = api_key.strip()
    if not token:
        msg = (
            f"onemap_themes_api source '{source.source_name}' requires an ONEMAP themes API token "
            "(configure ONEMAP_EMAIL/ONEMAP_PASSWORD so a token can be resolved)"
        )
        raise ValueError(msg)

    auth_header = token if token.lower().startswith("bearer ") else f"Bearer {token}"
    endpoint = f"{ONEMAP_THEMES_BASE_URL}/retrieveTheme"

    async with httpx.AsyncClient(timeout=_ONEMAP_THEMES_TIMEOUT_SECONDS) as client:
        resp = await client.get(
            endpoint,
            params={"queryName": source.dataset_id},
            headers={"Authorization": auth_header},
        )
        resp.raise_for_status()
        body = resp.json()

    rows = _parse_onemap_themes_rows(
        body,
        source_name=source.source_name,
        dataset_id=source.dataset_id,
    )
    if not rows:
        msg = (
            f"OneMap Themes queryName '{source.dataset_id}' returned 0 records "
            f"for source '{source.source_name}'"
        )
        raise ValueError(msg)

    logger.info(
        "onemap_themes_fetch_complete",
        source_name=source.source_name,
        dataset_id=source.dataset_id,
        record_count=len(rows),
    )
    return rows


async def _fetch_wikipedia_shopping_malls_payload(
    source: GeoSourceDefinition,
    *,
    session: AsyncSession | None = None,
    load_report: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Fetch Singapore shopping malls from Wikipedia and geocode them."""
    if session is None:
        msg = (
            f"wikipedia_shopping_malls source '{source.source_name}' requires an AsyncSession "
            "for geocoding cache access"
        )
        raise ValueError(msg)
    if not source.dataset_id:
        msg = (
            f"wikipedia_shopping_malls source '{source.source_name}' requires "
            "a dataset_id page URL"
        )
        raise ValueError(msg)

    page_url = source.dataset_id.strip()
    page_title = _parse_wikipedia_page_title(page_url)
    async with httpx.AsyncClient(timeout=_WIKIPEDIA_TIMEOUT_SECONDS) as client:
        resp = await client.get(
            _WIKIPEDIA_API_URL,
            params={
                "action": "parse",
                "page": page_title,
                "prop": "wikitext",
                "format": "json",
                "formatversion": "2",
            },
            headers={"User-Agent": _WIKIPEDIA_USER_AGENT},
        )
        resp.raise_for_status()
        payload = resp.json()
    parse_payload = payload.get("parse")
    wikitext = parse_payload.get("wikitext") if isinstance(parse_payload, dict) else None
    if not isinstance(wikitext, str) or not wikitext.strip():
        msg = (
            f"Wikipedia shopping mall source '{source.source_name}' received an unexpected "
            "MediaWiki API payload (missing parse.wikitext)"
        )
        raise ValueError(msg)

    mall_names = _extract_wikipedia_shopping_mall_names(
        wikitext,
        source_name=source.source_name,
        page_url=page_url,
    )
    if not mall_names:
        msg = (
            f"Wikipedia shopping mall source '{source.source_name}' extracted 0 malls "
            f"from '{page_url}'"
        )
        raise ValueError(msg)

    location_overrides = _load_wikipedia_shopping_mall_location_overrides()
    geocoder = create_geocoding_service()
    resolved_coordinates: dict[str, tuple[float, float]] = {}
    unresolved_names: list[str] = []
    override_hit_count = 0
    for mall_name in mall_names:
        override = location_overrides.get(_normalize_shopping_mall_override_key(mall_name))
        if override is not None:
            resolved_coordinates[mall_name] = override
            override_hit_count += 1
        else:
            unresolved_names.append(mall_name)

    passes_executed = 0
    try:
        for pass_index in range(_WIKIPEDIA_GEOCODE_MAX_PASSES):
            if not unresolved_names:
                break
            passes_executed = pass_index + 1
            if pass_index > 0:
                delay = _WIKIPEDIA_GEOCODE_RETRY_DELAYS_SECONDS[pass_index - 1]
                logger.info(
                    "wikipedia_shopping_malls_geocode_retry",
                    source_name=source.source_name,
                    retry_pass=pass_index + 1,
                    delay_seconds=delay,
                    unresolved_count=len(unresolved_names),
                )
                await asyncio.sleep(delay)

            next_unresolved: list[str] = []
            for mall_name in unresolved_names:
                result = await _resolve_wikipedia_mall_geocode(
                    geocoder=geocoder,
                    session=session,
                    mall_name=mall_name,
                    pass_index=pass_index,
                )
                if result is None:
                    next_unresolved.append(mall_name)
                    continue
                resolved_coordinates[mall_name] = (result.lat, result.lon)
            unresolved_names = next_unresolved
    finally:
        await geocoder.close()

    geocoded_rows: list[dict[str, Any]] = []
    id_counts: dict[str, int] = {}
    for mall_name in mall_names:
        coordinates = resolved_coordinates.get(mall_name)
        if coordinates is None:
            continue
        lat, lon = coordinates

        mall_id = _build_wikipedia_mall_id(mall_name)
        next_suffix = id_counts.get(mall_id, 0) + 1
        id_counts[mall_id] = next_suffix
        if next_suffix > 1:
            mall_id = f"{mall_id}-{next_suffix}"

        geocoded_rows.append(
            {
                "id": mall_id,
                "name": mall_name,
                "lat": lat,
                "lon": lon,
                "lifecycle_state": "operational",
                "source_page": page_url,
            }
        )

    failed_names = sorted(unresolved_names, key=str.casefold)
    if load_report is not None:
        load_report["wikipedia_shopping_malls"] = {
            "extracted_count": len(mall_names),
            "geocoded_count": len(geocoded_rows),
            "retry_passes": passes_executed,
            "unresolved_names": failed_names,
        }

    coverage = len(geocoded_rows) / len(mall_names)
    if coverage < _WIKIPEDIA_GEOCODE_MIN_COVERAGE:
        msg = (
            "Wikipedia shopping mall geocoding coverage too low for source "
            f"'{source.source_name}': geocoded={len(geocoded_rows)} extracted={len(mall_names)} "
            f"(coverage={coverage:.1%})"
        )
        raise ValueError(msg)

    if failed_names:
        logger.warning(
            "wikipedia_shopping_malls_partial_geocode",
            source_name=source.source_name,
            extracted_count=len(mall_names),
            geocoded_count=len(geocoded_rows),
            failed_count=len(failed_names),
            failed_names=failed_names,
            retry_passes=passes_executed,
        )
    if override_hit_count:
        logger.info(
            "wikipedia_shopping_malls_location_overrides_applied",
            source_name=source.source_name,
            override_count=override_hit_count,
        )
    logger.info(
        "wikipedia_shopping_malls_fetch_complete",
        source_name=source.source_name,
        page_url=page_url,
        extracted_count=len(mall_names),
        geocoded_count=len(geocoded_rows),
    )
    return geocoded_rows


async def _fetch_wikipedia_hospitals_payload(
    source: GeoSourceDefinition,
    *,
    session: AsyncSession | None = None,
    load_report: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Fetch Singapore hospitals from a Wikipedia list page."""
    if session is None:
        msg = (
            f"wikipedia_hospitals source '{source.source_name}' requires an AsyncSession "
            "for geocoding cache access"
        )
        raise ValueError(msg)
    if not source.dataset_id:
        msg = (
            f"wikipedia_hospitals source '{source.source_name}' requires "
            "a dataset_id page URL"
        )
        raise ValueError(msg)

    page_url = source.dataset_id.strip()
    page_title = _parse_wikipedia_page_title(page_url)
    async with httpx.AsyncClient(timeout=_WIKIPEDIA_TIMEOUT_SECONDS) as client:
        resp = await client.get(
            _WIKIPEDIA_API_URL,
            params={
                "action": "parse",
                "page": page_title,
                "prop": "wikitext",
                "format": "json",
                "formatversion": "2",
            },
            headers={"User-Agent": _WIKIPEDIA_USER_AGENT},
        )
        resp.raise_for_status()
        payload = resp.json()

    parse_payload = payload.get("parse")
    wikitext = parse_payload.get("wikitext") if isinstance(parse_payload, dict) else None
    if not isinstance(wikitext, str) or not wikitext.strip():
        msg = (
            f"Wikipedia hospital source '{source.source_name}' received an unexpected "
            "MediaWiki API payload (missing parse.wikitext)"
        )
        raise ValueError(msg)

    hospital_names = _extract_wikipedia_hospital_names(
        wikitext,
        source_name=source.source_name,
        page_url=page_url,
    )
    if not hospital_names:
        msg = (
            f"Wikipedia hospital source '{source.source_name}' extracted 0 hospitals "
            f"from '{page_url}'"
        )
        raise ValueError(msg)

    # Pre-populate with coordinate overrides so known-bad geocoder results
    # are bypassed entirely (e.g. "Changi General Hospital" → Outram).
    geodata_overrides = load_property_coordinate_overrides(
        path=_GEODATA_COORDINATE_OVERRIDES_PATH,
    )
    resolved_coordinates: dict[str, tuple[float, float]] = {}
    for name in hospital_names:
        key = normalize_property_override_key(name)
        if key in geodata_overrides:
            resolved_coordinates[name] = geodata_overrides[key]

    geocoder = create_geocoding_service()
    passes_executed = 0
    try:
        for pass_index in range(_NON_COORDINATE_GEOCODE_MAX_PASSES):
            pending = [name for name in hospital_names if name not in resolved_coordinates]
            if not pending:
                break
            passes_executed = pass_index + 1

            if pass_index > 0:
                delay = _compute_non_coordinate_geocode_retry_delay(pass_index=pass_index)
                logger.info(
                    "wikipedia_hospitals_geocode_retry",
                    source_name=source.source_name,
                    pass_index=pass_index,
                    delay_seconds=round(delay, 3),
                    unresolved_count=len(pending),
                )
                await asyncio.sleep(delay)

            for hospital_name in pending:
                result = await _resolve_wikipedia_hospital_geocode(
                    geocoder=geocoder,
                    session=session,
                    hospital_name=hospital_name,
                    pass_index=pass_index,
                )
                if result is None:
                    continue
                lat = getattr(result, "lat", None)
                lon = getattr(result, "lon", None)
                if lat is None or lon is None:
                    continue
                resolved_coordinates[hospital_name] = (float(lat), float(lon))
    finally:
        await geocoder.close()

    rows: list[dict[str, Any]] = []
    unresolved_names: list[str] = []
    for name in hospital_names:
        coordinates = resolved_coordinates.get(name)
        if coordinates is None:
            unresolved_names.append(name)
            continue
        lat, lon = coordinates
        rows.append(
            {
                "id": _build_wikipedia_hospital_id(name),
                "name": name,
                "source_page": page_url,
                "lat": lat,
                "lon": lon,
                "lifecycle_state": "operational",
            }
        )

    if load_report is not None:
        load_report["wikipedia_hospitals"] = {
            "extracted_count": len(hospital_names),
            "geocoded_count": len(rows),
            "retry_passes": passes_executed,
            "unresolved_names": unresolved_names,
            "status": "degraded" if unresolved_names else "success",
        }

    coverage = len(rows) / len(hospital_names)
    if coverage < _WIKIPEDIA_GEOCODE_MIN_COVERAGE:
        msg = (
            f"Wikipedia hospital geocoding coverage too low for source "
            f"'{source.source_name}': geocoded={len(rows)} extracted={len(hospital_names)} "
            f"(required >= {_WIKIPEDIA_GEOCODE_MIN_COVERAGE:.0%})"
        )
        raise ValueError(msg)

    if unresolved_names:
        logger.warning(
            "wikipedia_hospitals_partial_geocode",
            source_name=source.source_name,
            extracted_count=len(hospital_names),
            geocoded_count=len(rows),
            failed_count=len(unresolved_names),
            failed_names=unresolved_names,
            retry_passes=passes_executed,
        )

    logger.info(
        "wikipedia_hospitals_fetch_complete",
        source_name=source.source_name,
        page_url=page_url,
        extracted_count=len(hospital_names),
        geocoded_count=len(rows),
    )
    return rows


def _wikipedia_mall_geocode_queries(
    mall_name: str,
    *,
    pass_index: int,
) -> tuple[str, ...]:
    query_candidates: list[str] = [
        f"{mall_name}, Singapore",
        mall_name,
    ]
    if pass_index >= 1:
        query_candidates.extend(
            [
                f"{mall_name} shopping mall, Singapore",
                f"{mall_name} shopping centre, Singapore",
            ]
        )
    if pass_index >= 2:
        query_candidates.extend(
            [
                f"{mall_name} mall, Singapore",
                f"{mall_name} centre, Singapore",
            ]
        )

    deduped: list[str] = []
    seen: set[str] = set()
    for query in query_candidates:
        normalized = " ".join(query.split()).strip()
        if not normalized:
            continue
        key = normalized.casefold()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(normalized)
    return tuple(deduped)


async def _resolve_wikipedia_mall_geocode(
    *,
    geocoder: Any,
    session: AsyncSession,
    mall_name: str,
    pass_index: int,
) -> Any | None:
    for query in _wikipedia_mall_geocode_queries(mall_name, pass_index=pass_index):
        result = await geocoder.resolve(
            session,
            project=mall_name,
            address=query,
        )
        if result is not None:
            return result
    return None


def _wikipedia_hospital_geocode_queries(
    hospital_name: str,
    *,
    pass_index: int,
) -> tuple[str, ...]:
    query_candidates: list[str] = [
        f"{hospital_name}, Singapore",
        hospital_name,
    ]
    if pass_index >= 1:
        query_candidates.extend(
            [
                f"{hospital_name} hospital, Singapore",
                f"{hospital_name} medical centre, Singapore",
            ]
        )
    if pass_index >= 2:
        query_candidates.append(f"{hospital_name} medical center, Singapore")

    deduped: list[str] = []
    seen: set[str] = set()
    for query in query_candidates:
        normalized = " ".join(query.split()).strip()
        if not normalized:
            continue
        key = normalized.casefold()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(normalized)
    return tuple(deduped)


async def _resolve_wikipedia_hospital_geocode(
    *,
    geocoder: Any,
    session: AsyncSession,
    hospital_name: str,
    pass_index: int,
) -> Any | None:
    for query in _wikipedia_hospital_geocode_queries(hospital_name, pass_index=pass_index):
        result = await geocoder.resolve(
            session,
            project=hospital_name,
            address=query,
        )
        if result is not None:
            return result
    return None


def _extract_wikipedia_shopping_mall_names(
    wikitext: str,
    *,
    source_name: str,
    page_url: str,
) -> list[str]:
    lines = wikitext.splitlines()
    if not lines:
        msg = (
            f"Wikipedia shopping mall source '{source_name}' returned empty wikitext "
            f"for '{page_url}'"
        )
        raise ValueError(msg)

    names: list[str] = []
    seen: set[str] = set()
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("*"):
            continue
        raw_item = stripped.lstrip("*").strip()
        if not raw_item:
            continue
        linked = _WIKILINK_PATTERN.sub(r"\1", raw_item)
        cleaned_name = _normalize_wikipedia_text(linked)
        if not cleaned_name:
            continue
        key = cleaned_name.casefold()
        if key in seen:
            continue
        seen.add(key)
        names.append(cleaned_name)

    return names


def _extract_wikipedia_hospital_names(
    wikitext: str,
    *,
    source_name: str,
    page_url: str,
) -> list[str]:
    lines = wikitext.splitlines()
    if not lines:
        msg = (
            f"Wikipedia hospital source '{source_name}' returned empty wikitext "
            f"for '{page_url}'"
        )
        raise ValueError(msg)

    # Track which sections we're in so we can skip defunct/upcoming hospitals.
    skip_sections = {
        "upcoming hospitals",
        "defunct hospitals",
        "see also",
        "references",
        "external links",
    }
    in_skip_section = False

    names: list[str] = []
    seen: set[str] = set()
    for line in lines:
        stripped = line.strip()

        # Detect section headers and decide whether to skip.
        if stripped.startswith("=="):
            section_title = stripped.strip("= ").casefold()
            in_skip_section = section_title in skip_sections
            continue

        if in_skip_section:
            continue

        # --- Strategy 1: bullet-list lines (original approach) ---
        if stripped.startswith("*"):
            raw_item = stripped.lstrip("*").strip()
            if not raw_item:
                continue
            cleaned_name = _extract_hospital_name_from_wikitext_fragment(raw_item)
            if cleaned_name:
                _add_hospital_name(cleaned_name, names=names, seen=seen)
            continue

        # --- Strategy 2: wikitable cell lines ---
        # The Singapore hospital list page stores operational hospitals in
        # sortable wikitables.  Each hospital row starts with "|[[Name]]".
        table_match = _WIKITABLE_CELL_WIKILINK_PATTERN.match(stripped)
        if table_match:
            cleaned_name = _normalize_wikipedia_text(table_match.group(1))
            if cleaned_name:
                _add_hospital_name(cleaned_name, names=names, seen=seen)

    return names


def _extract_hospital_name_from_wikitext_fragment(raw_item: str) -> str | None:
    """Extract a hospital name from a single wikitext bullet-list fragment."""
    wikilink_texts = _WIKILINK_PATTERN.findall(raw_item)
    hospital_links = [
        t for t in wikilink_texts if "hospital" in t.casefold()
    ]
    if hospital_links:
        return _normalize_wikipedia_text(hospital_links[0])
    # Fallback: clean the full line, then extract just the hospital
    # name by truncating at description boundaries.
    linked = _WIKILINK_PATTERN.sub(r"\1", raw_item)
    cleaned_full = _normalize_wikipedia_text(linked)
    return _truncate_hospital_name(cleaned_full) or None


def _is_hospital_name(name: str) -> bool:
    """Return True if *name* looks like a hospital or medical institution."""
    lowered = name.casefold()
    if "hospital" in lowered:
        return True
    return any(kw in lowered for kw in _HOSPITAL_EXTRA_KEYWORDS)


def _add_hospital_name(
    name: str,
    *,
    names: list[str],
    seen: set[str],
) -> None:
    """Append *name* to *names* if it passes the hospital-keyword filter."""
    if not _is_hospital_name(name):
        return
    lowered = name.casefold()
    if lowered in seen:
        return
    seen.add(lowered)
    names.append(name)


def _normalize_wikipedia_text(value: str) -> str:
    # Strip <ref>...</ref> and <ref .../> tags first (contain citations).
    without_ref_tags = _WIKIPEDIA_REF_TAG_PATTERN.sub("", value)
    without_ref_tags = _WIKIPEDIA_REF_SELFCLOSE_PATTERN.sub("", without_ref_tags)
    # Strip {{template}} markup.
    without_templates = _WIKIPEDIA_TEMPLATE_PATTERN.sub("", without_ref_tags)
    # Strip remaining HTML tags.
    without_html = _WIKIPEDIA_HTML_TAG_PATTERN.sub("", without_templates)
    # Strip [bracketed refs] and wiki bold/italic markup.
    without_refs = _WIKIPEDIA_REFERENCE_PATTERN.sub("", without_html)
    without_markup = without_refs.replace("'''", "").replace("''", "")
    return " ".join(without_markup.split()).strip()


_HOSPITAL_NAME_TRUNCATION_PATTERN = re.compile(
    r"""
    (?:                         # Truncate at:
        \.\s                    #   sentence boundary
        |,\s*(?:which|to\sbe)  #   relative clause
        |\s+in\s+[A-Z]         #   location descriptor ("in Bedok")
    )
    """,
    re.VERBOSE,
)


def _truncate_hospital_name(cleaned_text: str) -> str:
    """Extract the hospital name portion from a Wikipedia description line.

    Drops trailing descriptions, location clauses, and relative clauses
    so the result is a geocode-friendly name like "Eastern General Hospital (EGH)".
    """
    m = _HOSPITAL_NAME_TRUNCATION_PATTERN.search(cleaned_text)
    if m:
        truncated = cleaned_text[: m.start()].strip().rstrip(",")
        if truncated:
            return truncated
    # Last resort: truncate at first period-end.
    if cleaned_text.endswith("."):
        return cleaned_text[:-1].strip()
    return cleaned_text


def _parse_wikipedia_page_title(dataset_id: str) -> str:
    parsed = urlparse(dataset_id)
    if parsed.scheme and parsed.netloc:
        path = parsed.path or ""
        marker = "/wiki/"
        if marker not in path:
            msg = (
                "Wikipedia dataset_id URL must contain '/wiki/' path segment "
                f"(got: {dataset_id})"
            )
            raise ValueError(msg)
        title = path.split(marker, maxsplit=1)[1]
        decoded = unquote(title).strip()
        if not decoded:
            raise ValueError("Wikipedia page title resolved to empty string")
        return decoded
    return dataset_id.strip()


def _build_wikipedia_mall_id(name: str) -> str:
    slug = _MALL_ID_SANITIZE_PATTERN.sub("-", name.casefold()).strip("-")
    if not slug:
        slug = "unknown"
    return f"wiki-sg-mall:{slug}"


def _build_wikipedia_hospital_id(name: str) -> str:
    slug = _HOSPITAL_ID_SANITIZE_PATTERN.sub("-", name.casefold()).strip("-")
    if not slug:
        slug = "unknown"
    return f"wiki-sg-hospital:{slug}"


def _normalize_shopping_mall_override_key(name: str) -> str:
    return " ".join(name.split()).strip().casefold()


def _parse_wikipedia_shopping_mall_location_overrides_payload(
    raw: Any,
    *,
    source_path: Path,
) -> dict[str, tuple[float, float]]:
    if not isinstance(raw, dict):
        raise ValueError(
            "shopping mall location overrides file must be a mapping at top level "
            f"(got {type(raw).__name__}) in {source_path}"
        )

    raw_overrides = raw.get("overrides")
    if not isinstance(raw_overrides, dict):
        raise ValueError(
            "shopping mall location overrides file must define an 'overrides' mapping "
            f"in {source_path}"
        )

    overrides: dict[str, tuple[float, float]] = {}
    for raw_name, raw_coords in raw_overrides.items():
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ValueError(
                "shopping mall location override keys must be non-empty strings "
                f"in {source_path}"
            )
        if not isinstance(raw_coords, dict):
            raise ValueError(
                f"shopping mall location override '{raw_name}' must be a mapping with lat/lon"
            )

        lat = raw_coords.get("lat")
        lon = raw_coords.get("lon")
        try:
            parsed_lat = float(lat)
            parsed_lon = float(lon)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"shopping mall location override '{raw_name}' must define numeric lat/lon "
                f"(got lat={lat!r}, lon={lon!r})"
            ) from exc

        overrides[_normalize_shopping_mall_override_key(raw_name)] = (
            parsed_lat,
            parsed_lon,
        )

    return overrides


def _load_wikipedia_shopping_mall_location_overrides(
    path: Path | None = None,
    json_path: Path | None = None,
) -> dict[str, tuple[float, float]]:
    overrides: dict[str, tuple[float, float]] = {}

    yaml_path = path or _SHOPPING_MALL_LOCATION_OVERRIDES_PATH
    effective_json_path: Path | None
    if json_path is not None:
        effective_json_path = json_path
    elif path is None:
        effective_json_path = _SHOPPING_MALL_LOCATION_OVERRIDES_JSON_PATH
    else:
        effective_json_path = None

    override_paths: list[Path] = [yaml_path]
    if effective_json_path is not None:
        override_paths.append(effective_json_path)

    for overrides_path in override_paths:
        if not overrides_path.exists():
            continue

        if overrides_path.suffix.lower() == ".json":
            raw = json.loads(overrides_path.read_text())
        else:
            raw = yaml.safe_load(overrides_path.read_text())
        parsed = _parse_wikipedia_shopping_mall_location_overrides_payload(
            raw or {},
            source_path=overrides_path,
        )
        # Overlay semantics: later files in override_paths win.
        overrides.update(parsed)

    return overrides


def _parse_onemap_themes_rows(
    payload: dict[str, Any],
    *,
    source_name: str,
    dataset_id: str,
) -> list[dict[str, Any]]:
    """Return normalized OneMap theme rows with deterministic id/name/lat/lon fields."""
    raw_items: list[dict[str, Any]]

    srch_results = payload.get("SrchResults")
    if isinstance(srch_results, list):
        raw_items = [item for item in srch_results if isinstance(item, dict)]
    else:
        results = payload.get("results")
        if isinstance(results, list):
            raw_items = [item for item in results if isinstance(item, dict)]
        else:
            features = payload.get("features")
            if isinstance(features, list):
                raw_items = []
                for feature in features:
                    if not isinstance(feature, dict):
                        continue
                    props = feature.get("properties")
                    row = dict(props) if isinstance(props, dict) else {}
                    geometry = feature.get("geometry")
                    if isinstance(geometry, dict):
                        coords = geometry.get("coordinates")
                        if isinstance(coords, list) and len(coords) >= 2:
                            row["lon"] = coords[0]
                            row["lat"] = coords[1]
                    raw_items.append(row)
            else:
                msg = (
                    f"OneMap Themes response for '{source_name}' queryName '{dataset_id}' "
                    "must contain 'SrchResults', 'results', or 'features'"
                )
                raise ValueError(msg)

    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(raw_items):
        # Themes API includes a metadata row like {"FeatCount": "123"}.
        if set(item) == {"FeatCount"}:
            continue
        normalized.append(
            _normalize_onemap_theme_row(
                item,
                row_index=index,
                source_name=source_name,
                dataset_id=dataset_id,
            )
        )
    return normalized


def _normalize_onemap_theme_row(
    row: dict[str, Any],
    *,
    row_index: int,
    source_name: str,
    dataset_id: str,
) -> dict[str, Any]:
    """Normalize one OneMap theme row into adapter-friendly fields."""

    name_value = _first_non_blank_value(
        row,
        ("name", "NAME", "mall_name", "MALL_NAME"),
    )
    postal_value = _first_non_blank_value(
        row,
        (
            "ADDRESSPOSTALCODE",
            "addresspostalcode",
            "POSTAL",
            "postal",
            "postcode",
            "POSTCODE",
        ),
    )
    explicit_id = _first_non_blank_value(
        row,
        ("id", "ID", "OBJECTID", "objectid", "mall_id", "MALL_ID"),
    )
    external_id_value = explicit_id or postal_value or name_value
    if external_id_value is None:
        msg = (
            f"OneMap Themes source '{source_name}' queryName '{dataset_id}' row[{row_index}] "
            "is missing an identity field (id/postal/name)"
        )
        raise ValueError(msg)

    lat_value = _first_non_blank_value(
        row,
        ("lat", "Lat", "LAT", "latitude", "Latitude", "LATITUDE"),
    )
    lon_value = _first_non_blank_value(
        row,
        ("lon", "Lon", "LON", "lng", "Lng", "LNG", "longitude", "Longitude", "LONGITUDE"),
    )

    if lat_value is None or lon_value is None:
        lat_lng_value = _first_non_blank_value(row, ("LatLng", "latlng", "LATLNG"))
        if lat_lng_value is not None:
            lat_value, lon_value = _parse_lat_lng_pair(
                lat_lng_value,
                row_index=row_index,
                source_name=source_name,
                dataset_id=dataset_id,
            )

    if lat_value is None or lon_value is None:
        msg = (
            f"OneMap Themes source '{source_name}' queryName '{dataset_id}' row[{row_index}] "
            "is missing latitude/longitude fields"
        )
        raise ValueError(msg)

    try:
        lat = float(lat_value)
        lon = float(lon_value)
    except (TypeError, ValueError) as exc:
        msg = (
            f"OneMap Themes source '{source_name}' queryName '{dataset_id}' row[{row_index}] "
            f"has non-numeric coordinates: lat={lat_value!r}, lon={lon_value!r}"
        )
        raise ValueError(msg) from exc

    lifecycle_value = _first_non_blank_value(
        row,
        ("lifecycle_state", "LifecycleState", "status", "STATUS"),
    )
    normalized = dict(row)
    normalized["id"] = str(external_id_value).strip()
    normalized["name"] = (
        str(name_value).strip() if name_value is not None else str(external_id_value).strip()
    )
    normalized["lat"] = lat
    normalized["lon"] = lon
    normalized["lifecycle_state"] = (
        str(lifecycle_value).strip().lower() if lifecycle_value is not None else "operational"
    )
    return normalized


def _first_non_blank_value(row: dict[str, Any], aliases: tuple[str, ...]) -> Any:
    for alias in aliases:
        value = row.get(alias)
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return None


def _first_non_blank_value_case_insensitive(
    row: dict[str, Any],
    aliases: tuple[str, ...],
) -> Any:
    values_by_key = {str(key).casefold(): value for key, value in row.items()}
    for alias in aliases:
        value = values_by_key.get(alias.casefold())
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return None


def _parse_lat_lng_pair(
    value: Any,
    *,
    row_index: int,
    source_name: str,
    dataset_id: str,
) -> tuple[float, float]:
    text = str(value).strip()
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 2:
        msg = (
            f"OneMap Themes source '{source_name}' queryName '{dataset_id}' row[{row_index}] "
            f"has invalid LatLng value: {value!r}"
        )
        raise ValueError(msg)
    try:
        lat = float(parts[0])
        lon = float(parts[1])
    except (TypeError, ValueError) as exc:
        msg = (
            f"OneMap Themes source '{source_name}' queryName '{dataset_id}' row[{row_index}] "
            f"has non-numeric LatLng value: {value!r}"
        )
        raise ValueError(msg) from exc
    return lat, lon


def _parse_data_gov_response(
    content: str,
    *,
    dataset_id: str,
) -> list[dict[str, Any]]:
    """Parse a data.gov.sg download as GeoJSON or CSV.

    GeoJSON features are flattened: ``properties`` are lowercased and
    ``lat``/``lon`` are extracted from ``geometry.coordinates``.
    Per-dataset normalization (e.g. sports subtype classification) is applied
    regardless of the source format.
    """
    stripped = content.lstrip()
    if stripped.startswith("{"):
        return _parse_geojson(content, dataset_id=dataset_id)
    rows = _parse_csv(content)
    return _normalize_data_gov_rows(rows, dataset_id=dataset_id)


def _normalize_data_gov_rows(
    rows: list[dict[str, Any]],
    *,
    dataset_id: str,
) -> list[dict[str, Any]]:
    """Apply per-dataset normalization to parsed data.gov.sg rows."""
    for i, row in enumerate(rows):
        if dataset_id == _DATA_GOV_SUPERMARKET_DATASET_ID:
            rows[i] = _normalize_supermarket_data_gov_row(row)
        if dataset_id == _DATA_GOV_SPORTS_FACILITY_DATASET_ID:
            rows[i] = _normalize_sports_facility_data_gov_row(row)
        if dataset_id == _DATA_GOV_POLICE_STATION_DATASET_ID:
            rows[i] = _normalize_police_station_data_gov_row(row)
        if dataset_id == _DATA_GOV_PRESCHOOL_DATASET_ID:
            rows[i] = _normalize_preschool_data_gov_row(row)
        if dataset_id == _DATA_GOV_CHILDCARE_DATASET_ID:
            rows[i] = _normalize_childcare_data_gov_row(row)
    return rows


def _parse_geojson(content: str, *, dataset_id: str) -> list[dict[str, Any]]:
    data = json.loads(content)
    features = data.get("features")
    if not isinstance(features, list):
        msg = f"data.gov.sg dataset {dataset_id}: GeoJSON missing 'features' array"
        raise ValueError(msg)

    rows: list[dict[str, Any]] = []
    for feature in features:
        props = feature.get("properties") or {}
        row: dict[str, Any] = {k.lower(): v for k, v in props.items()}

        geometry = feature.get("geometry") or {}
        coords = geometry.get("coordinates")
        if isinstance(coords, list) and len(coords) >= 2:
            row["lon"] = coords[0]
            row["lat"] = coords[1]

        rows.append(row)
    return _normalize_data_gov_rows(rows, dataset_id=dataset_id)


def _normalize_supermarket_data_gov_row(row: dict[str, Any]) -> dict[str, Any]:
    description = row.get("description")
    if not isinstance(description, str) or not description.strip():
        return row

    attributes = _parse_supermarket_description_attributes(description)
    if not attributes:
        return row

    for key, value in attributes.items():
        row[key.lower()] = value

    lic_name = attributes.get("LIC_NAME")
    if lic_name:
        normalized_store_name = _to_title_case(lic_name)
        row["store_name"] = normalized_store_name
        existing_name = str(row.get("name", "")).strip()
        if not existing_name or _KML_PLACEHOLDER_PATTERN.fullmatch(existing_name):
            row["name"] = normalized_store_name

    return row


def _normalize_sports_facility_data_gov_row(row: dict[str, Any]) -> dict[str, Any]:
    venue_name = _first_non_blank_value(
        row,
        ("venuename", "venue_name", "name"),
    )
    facility_value = _first_non_blank_value(
        row,
        (
            "sportsfacility",
            "sports_facility",
            "facility",
            "facilitytype",
            "facility_type",
            "type",
        ),
    )
    postal_code = _first_non_blank_value(
        row,
        ("postalcode", "postal_code", "postcode", "postal"),
    )
    subtype_input = _first_non_blank_value(
        row,
        ("sportssubtype", "sports_subtype"),
    )
    subtype_source = subtype_input or facility_value or venue_name
    sports_subtype = _normalize_sports_facility_subtype(subtype_source)
    row["sports_subtype"] = sports_subtype

    resolved_name = str(venue_name).strip() if venue_name is not None else ""
    if not resolved_name and facility_value is not None:
        resolved_name = str(facility_value).strip()
    if not resolved_name:
        resolved_name = "Unknown Sports Facility"
    row["name"] = resolved_name

    if _is_blank_text_value(row.get("external_id")):
        row["external_id"] = _build_sports_facility_external_id(
            venue_name=resolved_name,
            postal_code=postal_code,
            sports_subtype=sports_subtype,
        )
    return row


def _normalize_sports_facility_subtype(value: Any) -> str:
    if _is_blank_text_value(value):
        return "other"
    normalized = str(value).strip().casefold()
    for canonical_subtype, keywords in _SPORTS_FACILITY_SUBTYPE_RULES:
        if any(keyword in normalized for keyword in keywords):
            return canonical_subtype
    return "other"


def _build_sports_facility_external_id(
    *,
    venue_name: str,
    postal_code: Any,
    sports_subtype: str = "other",
) -> str:
    name_slug = _SPORTS_ID_SANITIZE_PATTERN.sub("-", venue_name.casefold()).strip("-")
    if not name_slug:
        name_slug = "unknown"
    postal_text = str(postal_code).strip() if postal_code is not None else ""
    return f"sports-facility:{name_slug}|{postal_text or 'na'}|{sports_subtype}"


def _normalize_police_station_data_gov_row(row: dict[str, Any]) -> dict[str, Any]:
    station_name = _first_non_blank_value(
        row,
        (
            "name",
            "station_name",
            "bldg",
            "description",
            "buildingname",
            "building_name",
            "agency",
        ),
    )
    postal_code = _first_non_blank_value(
        row,
        ("postcode", "postalcode", "postal_code", "postal"),
    )
    explicit_id = _first_non_blank_value(
        row,
        (
            "id",
            "external_id",
            "station_code",
            "stationcode",
            "site_cd",
            # objectid is excluded: it is a GIS layer row-sequence number in the
            # SPF dataset, not a meaningful station identifier.  Using it would
            # produce opaque numeric external_ids (e.g. "1303") instead of the
            # stable name+postal slug.
        ),
    )

    resolved_name = str(station_name).strip() if station_name is not None else ""
    if not resolved_name and explicit_id is not None:
        resolved_name = str(explicit_id).strip()
    if not resolved_name:
        resolved_name = "Unknown Police Station"
    row["name"] = resolved_name

    if _is_blank_text_value(row.get("external_id")):
        row["external_id"] = _build_police_station_external_id(
            explicit_id=explicit_id,
            station_name=resolved_name,
            postal_code=postal_code,
        )
    return row


def _build_police_station_external_id(
    *,
    explicit_id: Any,
    station_name: str,
    postal_code: Any,
) -> str:
    if not _is_blank_text_value(explicit_id):
        return str(explicit_id).strip()

    name_slug = _POLICE_ID_SANITIZE_PATTERN.sub("-", station_name.casefold()).strip("-")
    if not name_slug:
        name_slug = "unknown"
    postal_text = str(postal_code).strip() if postal_code is not None else ""
    return f"police-station:{name_slug}|{postal_text or 'na'}"


def _normalize_preschool_data_gov_row(row: dict[str, Any]) -> dict[str, Any]:
    """Extract preschool name and code from KML-style Description HTML.

    The ECDA preschool GeoJSON from data.gov.sg uses KML-converted features
    where ``Name`` is a placeholder like ``kml_1`` and the real attributes
    (``CENTRE_NAME``, ``CENTRE_CODE``, etc.) are embedded in an HTML table
    inside the ``Description`` property.
    """
    description = row.get("description")
    if not isinstance(description, str) or not description.strip():
        return row

    attributes = _parse_kml_description_attributes(description)
    if not attributes:
        return row

    # Merge extracted attributes into the row (lowercased keys).
    for key, value in attributes.items():
        row[key.lower()] = value

    centre_name = attributes.get("CENTRE_NAME")
    if centre_name:
        normalized_name = _to_title_case(centre_name)
        row["centre_name"] = normalized_name
        existing_name = str(row.get("name", "")).strip()
        if not existing_name or _KML_PLACEHOLDER_PATTERN.fullmatch(existing_name):
            row["name"] = normalized_name

    centre_code = attributes.get("CENTRE_CODE")
    if centre_code:
        row["centre_code"] = centre_code.strip()

    return row


def _normalize_childcare_data_gov_row(row: dict[str, Any]) -> dict[str, Any]:
    """Extract childcare centre name and code from KML-style Description HTML.

    The ECDA childcare GeoJSON from data.gov.sg uses the same KML-converted
    format as preschools: ``Name`` is a placeholder like ``kml_1`` and the real
    attributes (``CENTRE_NAME``, ``CENTRE_CODE``, etc.) are in an HTML table
    inside the ``Description`` property.
    """
    description = row.get("description")
    if not isinstance(description, str) or not description.strip():
        return row

    attributes = _parse_kml_description_attributes(description)
    if not attributes:
        return row

    # Merge extracted attributes into the row (lowercased keys).
    for key, value in attributes.items():
        row[key.lower()] = value

    centre_name = attributes.get("CENTRE_NAME")
    if centre_name:
        normalized_name = _to_title_case(centre_name)
        row["centre_name"] = normalized_name
        existing_name = str(row.get("name", "")).strip()
        if not existing_name or _KML_PLACEHOLDER_PATTERN.fullmatch(existing_name):
            row["name"] = normalized_name

    centre_code = attributes.get("CENTRE_CODE")
    if centre_code:
        row["centre_code"] = centre_code.strip()

    return row


def _is_blank_text_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


def _parse_kml_description_attributes(description: str) -> dict[str, str]:
    """Parse key-value pairs from a KML-style Description HTML table.

    data.gov.sg KML-converted GeoJSON features embed real attributes in an
    HTML ``<table>`` inside the ``Description`` property using
    ``<th>KEY</th><td>VALUE</td>`` rows.  Keys are returned uppercased.
    """
    pairs: dict[str, str] = {}
    normalized_html = html.unescape(description)
    for match in _SUPERMARKET_DESCRIPTION_ROW_PATTERN.finditer(normalized_html):
        raw_key = match.group("key")
        raw_value = match.group("value")
        key = _strip_html(raw_key).upper()
        value = _strip_html(raw_value)
        if key and value:
            pairs[key] = value
    return pairs


def _parse_supermarket_description_attributes(description: str) -> dict[str, str]:
    return _parse_kml_description_attributes(description)


def _strip_html(value: str) -> str:
    without_tags = _HTML_TAG_PATTERN.sub(" ", value)
    return _WHITESPACE_PATTERN.sub(" ", without_tags).strip()


def _to_title_case(value: str) -> str:
    compact = _WHITESPACE_PATTERN.sub(" ", value).strip()
    return compact.title()


def _parse_csv(content: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(content))
    return [{k.lower(): v for k, v in row.items()} for row in reader]


def _parse_source_definition(dataset_key: str, raw: dict[str, Any]) -> GeoSourceDefinition:
    source_name = str(raw.get("source_name", "")).strip()
    adapter = str(raw.get("adapter", "")).strip()
    extraction_method = str(raw.get("extraction_method", "")).strip()
    path_text = str(raw.get("path", "")).strip()
    dataset_id = str(raw.get("dataset_id", "")).strip() or None

    missing: list[str] = []
    if not source_name:
        missing.append("source_name")
    if not adapter:
        missing.append("adapter")
    if not extraction_method:
        missing.append("extraction_method")

    # path is required for fixture_json and shapefile;
    # dataset_id is required for data_gov_sg_api, lta_datamall_api,
    # onemap_themes_api, wikipedia_shopping_malls, and wikipedia_hospitals
    if extraction_method in ("basemap_places", "fixture_json", "shapefile") and not path_text:
        missing.append("path")
    if extraction_method in {
        "data_gov_sg_api",
        "lta_datamall_api",
        "onemap_themes_api",
        "wikipedia_shopping_malls",
        "wikipedia_hospitals",
    } and not dataset_id:
        missing.append("dataset_id")

    if missing:
        msg = (
            f"Dataset '{dataset_key}' source configuration missing required field(s): "
            f"{', '.join(missing)}"
        )
        raise ValueError(msg)

    path: Path | None = None
    if path_text:
        path = Path(path_text)
        if not path.is_absolute():
            path = (_PROJECT_ROOT / path).resolve()

    return GeoSourceDefinition(
        source_name=source_name,
        adapter=adapter,
        extraction_method=extraction_method,
        path=path,
        dataset_id=dataset_id,
        sample=raw.get("sample") is True,
    )
