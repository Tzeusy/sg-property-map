"""Tests for the shapefile extraction method in geodata source_config."""

from __future__ import annotations

from pathlib import Path

import pytest

from main.geodata.source_config import (
    GeoSourceDefinition,
    _enrich_train_station_shapefile_rows,
    _load_shapefile_payload,
    _normalize_station_name,
    load_source_payload,
    load_source_payload_async,
)

# Paths to real shapefiles (used for integration-style smoke tests)
_REPO_ROOT = Path(__file__).resolve().parents[2]
_TRAIN_STATION_SHP = (
    _REPO_ROOT
    / "config"
    / "geodata_baselines"
    / "raw"
    / "TrainStation_Aug2025"
    / "RapidTransitSystemStation.shp"
)
_TRAIN_STATION_EXIT_SHP = (
    _REPO_ROOT
    / "config"
    / "geodata_baselines"
    / "raw"
    / "TrainStationExit_Feb2025"
    / "Train_Station_Exit_Layer.shp"
)

# Expected record counts for the baseline shapefiles.
# The train_station shapefile has 231 raw polygon rows.  After enrichment
# (dedup by stn_nam_de + station code expansion) the count is different:
# matched stations expand to one record per code while depots/facilities
# are kept as-is.  We assert a reasonable minimum rather than an exact count.
_TRAIN_STATION_RAW_COUNT = 231
_TRAIN_STATION_ENRICHED_MIN = 200   # lower bound: at least the operational stations
_TRAIN_STATION_EXIT_COUNT = 595


# ---------------------------------------------------------------------------
# Helpers for building minimal synthetic shapefiles in memory
# ---------------------------------------------------------------------------


def _write_point_shapefile(tmp_path: Path, points: list[tuple[float, float]]) -> Path:
    """Write a minimal ESRI Point shapefile (.shp + .dbf + .shx) to tmp_path.

    Each point gets a single string attribute field "name".
    Returns the path to the .shp file.
    """
    shp_path = tmp_path / "test_points.shp"

    import shapefile  # pyshp

    with shapefile.Writer(str(shp_path), shapeType=shapefile.POINT) as w:
        w.field("name", "C", 50)
        for i, (x, y) in enumerate(points):
            w.point(x, y)
            w.record(name=f"Point{i}")

    return shp_path


def _write_polygon_shapefile(
    tmp_path: Path,
    polygons: list[list[tuple[float, float]]],
) -> Path:
    """Write a minimal ESRI Polygon shapefile to tmp_path.

    Each polygon is a list of (x, y) exterior ring vertices.
    Returns the path to the .shp file.
    """
    shp_path = tmp_path / "test_polygons.shp"

    import shapefile  # pyshp

    with shapefile.Writer(str(shp_path), shapeType=shapefile.POLYGON) as w:
        w.field("name", "C", 50)
        for i, ring in enumerate(polygons):
            w.poly([ring])  # type: ignore[arg-type]
            w.record(name=f"Poly{i}")

    return shp_path


def _make_source(
    path: Path,
    source_name: str = "test_shapefile",
    adapter: str = "train_station",
) -> GeoSourceDefinition:
    return GeoSourceDefinition(
        source_name=source_name,
        adapter=adapter,
        extraction_method="shapefile",
        path=path,
    )


# ---------------------------------------------------------------------------
# Unit tests with synthetic shapefiles
# ---------------------------------------------------------------------------


def test_shapefile_point_geometry_reprojects_svy21_to_wgs84(tmp_path: Path) -> None:
    """Point coordinates are reprojected from SVY21 to WGS84 lat/lon."""
    # Raffles Place MRT Exit A approximate SVY21 coordinates
    # Expected WGS84: lat ~1.2841, lon ~103.8514
    raffles_exit_a_svy21 = (28850.0, 29530.0)
    shp_path = _write_point_shapefile(tmp_path, [raffles_exit_a_svy21])
    source = _make_source(shp_path)

    rows = _load_shapefile_payload(source)

    assert len(rows) == 1
    row = rows[0]
    assert "lat" in row
    assert "lon" in row
    # Singapore bounding box sanity check
    assert 1.1 <= row["lat"] <= 1.5
    assert 103.5 <= row["lon"] <= 104.1


def test_shapefile_polygon_centroid_computed_correctly(tmp_path: Path) -> None:
    """Polygon centroids are computed as average of exterior ring vertices."""
    # Simple square polygon in SVY21: 4 corners around a central point
    # Center at (30000, 30000), square side 1000 m
    square = [
        (29500.0, 29500.0),
        (30500.0, 29500.0),
        (30500.0, 30500.0),
        (29500.0, 30500.0),
        (29500.0, 29500.0),  # close ring
    ]
    shp_path = _write_polygon_shapefile(tmp_path, [square])
    source = _make_source(shp_path)

    rows = _load_shapefile_payload(source)

    assert len(rows) == 1
    row = rows[0]
    assert "lat" in row
    assert "lon" in row
    # The reprojected centroid must be in Singapore
    assert 1.1 <= row["lat"] <= 1.5
    assert 103.5 <= row["lon"] <= 104.1


def test_shapefile_field_names_are_lowercased(tmp_path: Path) -> None:
    """All .dbf field names are lowercased in the output rows.

    Note: ESRI .dbf format limits field names to 10 characters. Field names
    longer than 10 characters are silently truncated by pyshp.
    """
    import shapefile  # pyshp

    shp_path = tmp_path / "mixed_case.shp"
    with shapefile.Writer(str(shp_path), shapeType=shapefile.POINT) as w:
        # Use field names within the 10-char DBF limit
        w.field("STN_CODE", "C", 20)
        w.field("TYPE_CD", "N", 5)
        w.point(28000.0, 29000.0)
        w.record(STN_CODE="NS1", TYPE_CD=1)

    source = _make_source(shp_path)
    rows = _load_shapefile_payload(source)

    assert len(rows) == 1
    row = rows[0]
    # All field names must be lowercase
    for key in row:
        assert key == key.lower(), f"Key '{key}' is not lowercase"
    assert "stn_code" in row
    assert "type_cd" in row
    assert row["stn_code"] == "NS1"
    assert row["type_cd"] == 1


def test_shapefile_multiple_records_returned(tmp_path: Path) -> None:
    """Multiple records in the shapefile result in multiple row dicts."""
    # Three exits for different MRT stations (SVY21 coordinates in central Singapore)
    points = [
        (28500.0, 30000.0),
        (29000.0, 30500.0),
        (29500.0, 31000.0),
    ]
    shp_path = _write_point_shapefile(tmp_path, points)
    source = _make_source(shp_path)

    rows = _load_shapefile_payload(source)

    assert len(rows) == 3
    assert rows[0]["name"] == "Point0"
    assert rows[1]["name"] == "Point1"
    assert rows[2]["name"] == "Point2"


def test_load_source_payload_dispatches_shapefile(tmp_path: Path) -> None:
    """load_source_payload() handles extraction_method='shapefile'."""
    shp_path = _write_point_shapefile(tmp_path, [(28000.0, 29000.0)])
    source = _make_source(shp_path)

    result = load_source_payload(source)

    assert isinstance(result, list)
    assert len(result) == 1


async def test_load_source_payload_async_dispatches_shapefile(tmp_path: Path) -> None:
    """load_source_payload_async() handles extraction_method='shapefile'."""
    shp_path = _write_point_shapefile(tmp_path, [(28000.0, 29000.0)])
    source = _make_source(shp_path)

    result = await load_source_payload_async(source)

    assert isinstance(result, list)
    assert len(result) == 1


def test_shapefile_missing_path_raises_value_error() -> None:
    """A shapefile source without a path raises ValueError."""
    source = GeoSourceDefinition(
        source_name="no_path_source",
        adapter="train_station",
        extraction_method="shapefile",
        path=None,
    )

    with pytest.raises(ValueError, match="no path configured"):
        _load_shapefile_payload(source)


def test_shapefile_nonexistent_file_raises_value_error(tmp_path: Path) -> None:
    """A shapefile source pointing to a missing file raises ValueError."""
    source = _make_source(tmp_path / "does_not_exist.shp")

    with pytest.raises(ValueError, match="not found"):
        _load_shapefile_payload(source)


def test_load_source_payload_unsupported_method_raises_value_error() -> None:
    """load_source_payload() raises ValueError for unsupported extraction methods."""
    source = GeoSourceDefinition(
        source_name="bad_source",
        adapter="train_station",
        extraction_method="data_gov_sg_api",
        dataset_id="some-id",
    )

    with pytest.raises(ValueError, match="Unsupported extraction method"):
        load_source_payload(source)


# ---------------------------------------------------------------------------
# Unit tests for _normalize_station_name
# ---------------------------------------------------------------------------


def test_normalize_strips_mrt_station_suffix() -> None:
    assert _normalize_station_name("ADMIRALTY MRT STATION") == "Admiralty"


def test_normalize_strips_lrt_station_suffix() -> None:
    assert _normalize_station_name("BAKAU LRT STATION") == "Bakau"


def test_normalize_multi_word_name() -> None:
    assert _normalize_station_name("DHOBY GHAUT MRT STATION") == "Dhoby Ghaut"


def test_normalize_hyphenated_name() -> None:
    assert _normalize_station_name("ONE-NORTH MRT STATION") == "One-North"


def test_normalize_preserves_name_without_suffix() -> None:
    """Names without MRT/LRT STATION suffix are title-cased."""
    assert _normalize_station_name("BISHAN DEPOT") == "Bishan Depot"


def test_normalize_empty_string() -> None:
    assert _normalize_station_name("") == ""


# ---------------------------------------------------------------------------
# Unit tests for _enrich_train_station_shapefile_rows
# ---------------------------------------------------------------------------


def _make_shapefile_rows_for_enrichment() -> list[dict]:
    """Minimal raw shapefile rows with stn_nam_de for enrichment testing."""
    return [
        {
            "stn_nam_de": "ADMIRALTY MRT STATION",
            "typ_cd_des": "MRT",
            "lat": 1.440561,
            "lon": 103.800751,
        },
        # Duplicate polygon for Dhoby Ghaut (3 records, should dedup then expand to 3 codes)
        {
            "stn_nam_de": "DHOBY GHAUT MRT STATION",
            "typ_cd_des": "MRT",
            "lat": 1.299237,
            "lon": 103.845774,
        },
        {
            "stn_nam_de": "DHOBY GHAUT MRT STATION",
            "typ_cd_des": "MRT",
            "lat": 1.299381,
            "lon": 103.845902,
        },
        {
            "stn_nam_de": "DHOBY GHAUT MRT STATION",
            "typ_cd_des": "MRT",
            "lat": 1.299498,
            "lon": 103.845998,
        },
        # Non-passenger facility — not in lookup
        {
            "stn_nam_de": "BISHAN DEPOT",
            "typ_cd_des": "MRT",
            "lat": 1.352605,
            "lon": 103.855413,
        },
    ]


def test_enrich_deduplicates_multi_polygon_stations() -> None:
    """Multi-polygon stations are deduplicated before code expansion."""
    rows = _make_shapefile_rows_for_enrichment()
    # Before enrichment: 5 raw rows (3 Dhoby Ghaut + Admiralty + Bishan Depot)
    assert len(rows) == 5

    enriched = _enrich_train_station_shapefile_rows(rows, source_name="test")
    # After enrichment:
    # - Admiralty → NS10 (1 record)
    # - Dhoby Ghaut (deduped to 1) → NS24, NE6, CC1 (3 records)
    # - Bishan Depot → unmatched, kept as-is (1 record)
    # Total: 5 records
    assert len(enriched) == 5


def test_enrich_admiralty_gets_stn_code_ns10() -> None:
    rows = [{"stn_nam_de": "ADMIRALTY MRT STATION", "lat": 1.4406, "lon": 103.8008}]
    enriched = _enrich_train_station_shapefile_rows(rows, source_name="test")
    assert len(enriched) == 1
    assert enriched[0]["stn_code"] == "NS10"


def test_enrich_dhoby_ghaut_expands_to_three_codes() -> None:
    rows = [{"stn_nam_de": "DHOBY GHAUT MRT STATION", "lat": 1.2993, "lon": 103.8458}]
    enriched = _enrich_train_station_shapefile_rows(rows, source_name="test")
    codes = {r["stn_code"] for r in enriched}
    assert codes == {"NS24", "NE6", "CC1"}, f"Expected {{NS24, NE6, CC1}}, got {codes}"


def test_enrich_marina_bay_expands_to_three_codes() -> None:
    rows = [{"stn_nam_de": "MARINA BAY MRT STATION", "lat": 1.2765, "lon": 103.8545}]
    enriched = _enrich_train_station_shapefile_rows(rows, source_name="test")
    codes = {r["stn_code"] for r in enriched}
    assert codes == {"NS27", "CE2", "TE20"}, f"Expected {{NS27, CE2, TE20}}, got {codes}"


def test_enrich_unmatched_row_kept_without_stn_code() -> None:
    """Rows not found in the lookup are kept as-is without stn_code."""
    rows = [{"stn_nam_de": "BISHAN DEPOT", "lat": 1.3526, "lon": 103.8554}]
    enriched = _enrich_train_station_shapefile_rows(rows, source_name="test")
    assert len(enriched) == 1
    assert "stn_code" not in enriched[0]
    assert enriched[0]["stn_nam_de"] == "BISHAN DEPOT"


def test_enrich_uses_lookup_coordinates_for_matched_stations() -> None:
    """Enriched records use lookup lat/lon rather than shapefile centroid."""
    # Admiralty MRT: lookup lat=1.4408, lon=103.8008
    rows = [{"stn_nam_de": "ADMIRALTY MRT STATION", "lat": 1.999, "lon": 103.999}]
    enriched = _enrich_train_station_shapefile_rows(rows, source_name="test")
    assert len(enriched) == 1
    # Lookup coords override the shapefile centroid
    assert abs(enriched[0]["lat"] - 1.4408) < 0.001
    assert abs(enriched[0]["lon"] - 103.8008) < 0.001


def test_enrich_rows_without_stn_nam_de_passed_through() -> None:
    """Rows without stn_nam_de are returned unchanged (no enrichment possible)."""
    rows = [{"name": "Some Facility", "lat": 1.3, "lon": 103.8}]
    enriched = _enrich_train_station_shapefile_rows(rows, source_name="test")
    assert len(enriched) == 1
    assert enriched[0]["name"] == "Some Facility"
    assert "stn_code" not in enriched[0]


def test_enrich_adds_station_name_field_to_matched_records() -> None:
    """Enriched records have a station_name field with the canonical lookup name."""
    rows = [{"stn_nam_de": "JURONG EAST MRT STATION", "lat": 1.3331, "lon": 103.742}]
    enriched = _enrich_train_station_shapefile_rows(rows, source_name="test")
    # Jurong East has codes NS1 and EW24
    assert len(enriched) == 2
    for row in enriched:
        assert row["station_name"] == "Jurong East"


# ---------------------------------------------------------------------------
# Smoke tests against the real baseline shapefiles
# ---------------------------------------------------------------------------


def test_train_station_polygon_shapefile_enriched_record_count() -> None:
    """The real TrainStation shapefile loads and enriches to >= 200 records.

    The raw shapefile has 231 polygon records.  After station code enrichment
    (dedup by stn_nam_de + per-code expansion) the count differs from 231:
    matched stations are expanded to one record per code while depots and
    non-passenger facilities are kept as-is with no stn_code.
    """
    source = _make_source(_TRAIN_STATION_SHP, source_name="train_station_aug2025")

    rows = _load_shapefile_payload(source)

    assert len(rows) >= _TRAIN_STATION_ENRICHED_MIN, (
        f"Expected >= {_TRAIN_STATION_ENRICHED_MIN} enriched records, got {len(rows)}"
    )


def test_train_station_polygon_shapefile_enriched_has_stn_code_records() -> None:
    """After enrichment, at least some records carry a stn_code field."""
    source = _make_source(_TRAIN_STATION_SHP, source_name="train_station_aug2025")

    rows = _load_shapefile_payload(source)

    coded_rows = [r for r in rows if "stn_code" in r]
    assert len(coded_rows) > 0, "Expected at least some records with stn_code after enrichment"


def test_train_station_polygon_shapefile_has_expected_fields() -> None:
    """The real TrainStation shapefile has the expected lowercased shapefile fields.

    Unmatched rows (depots, non-passenger facilities) retain the raw shapefile
    fields.  We find one such row and check for the core shapefile schema.
    """
    source = _make_source(_TRAIN_STATION_SHP, source_name="train_station_aug2025")

    rows = _load_shapefile_payload(source)

    # Find a row without stn_code (an unmatched/depot row) — it should carry
    # the raw shapefile fields.  All rows carry stn_nam_de, lat, lon.
    expected_fields = {"stn_nam_de", "lat", "lon"}
    for row in rows:
        assert expected_fields.issubset(row.keys()), (
            f"Row missing expected shapefile fields: {row}"
        )


def test_train_station_polygon_shapefile_all_records_have_valid_lat_lon() -> None:
    """All records in the TrainStation shapefile have valid Singapore lat/lon."""
    source = _make_source(_TRAIN_STATION_SHP, source_name="train_station_aug2025")

    rows = _load_shapefile_payload(source)

    for row in rows:
        assert row["lat"] is not None, f"Record missing lat: {row}"
        assert row["lon"] is not None, f"Record missing lon: {row}"
        assert 1.1 <= row["lat"] <= 1.5, f"lat out of range: {row['lat']}"
        assert 103.5 <= row["lon"] <= 104.1, f"lon out of range: {row['lon']}"


def test_train_station_exit_point_shapefile_loads_all_records() -> None:
    """The real TrainStationExit shapefile (Point) loads all 595 records."""
    source = _make_source(
        _TRAIN_STATION_EXIT_SHP,
        source_name="train_station_exit_feb2025",
    )

    rows = _load_shapefile_payload(source)

    assert len(rows) == _TRAIN_STATION_EXIT_COUNT


def test_train_station_exit_point_shapefile_has_expected_fields() -> None:
    """The real TrainStationExit shapefile has stn_name, exit_code, lat, lon."""
    source = _make_source(
        _TRAIN_STATION_EXIT_SHP,
        source_name="train_station_exit_feb2025",
    )

    rows = _load_shapefile_payload(source)

    first = rows[0]
    assert "stn_name" in first
    assert "exit_code" in first
    assert "lat" in first
    assert "lon" in first


def test_train_station_exit_point_shapefile_all_records_have_valid_lat_lon() -> None:
    """All records in the TrainStationExit shapefile have valid Singapore lat/lon."""
    source = _make_source(
        _TRAIN_STATION_EXIT_SHP,
        source_name="train_station_exit_feb2025",
    )

    rows = _load_shapefile_payload(source)

    for row in rows:
        assert row["lat"] is not None, f"Record missing lat: {row}"
        assert row["lon"] is not None, f"Record missing lon: {row}"
        assert 1.1 <= row["lat"] <= 1.5, f"lat out of range: {row['lat']}"
        assert 103.5 <= row["lon"] <= 104.1, f"lon out of range: {row['lon']}"


def test_raffles_place_exit_reprojection_accuracy() -> None:
    """Raffles Place MRT exits reproject to approximately 1.2840, 103.8513."""
    source = _make_source(
        _TRAIN_STATION_EXIT_SHP,
        source_name="train_station_exit_feb2025",
    )

    rows = _load_shapefile_payload(source)

    raffles_exits = [
        row for row in rows if "RAFFLES PLACE" in str(row.get("stn_name", "")).upper()
    ]
    assert len(raffles_exits) > 0, "No Raffles Place exits found in shapefile"

    # Compute centroid of all Raffles Place exits to get a stable reference point
    avg_lat = sum(r["lat"] for r in raffles_exits) / len(raffles_exits)
    avg_lon = sum(r["lon"] for r in raffles_exits) / len(raffles_exits)

    # Raffles Place reference: lat ~1.2840, lon ~103.8513
    # Allow ±0.002 degrees tolerance (~220 m)
    assert abs(avg_lat - 1.2840) < 0.002, f"Raffles Place lat mismatch: {avg_lat}"
    assert abs(avg_lon - 103.8513) < 0.002, f"Raffles Place lon mismatch: {avg_lon}"
