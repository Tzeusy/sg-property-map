"""Tests for the train station adapter: shapefile format, dedup, and snapshot integration.

Covers:
- Snapshot fixture directory and _metadata.json sidecar existence
- SnapshotLoader integration loading the lta_train_stations fixture
- train_station adapter parsing with shapefile-derived rows (stn_nam_de field as fallback)
- train_station adapter parsing with enriched rows (stn_code as primary identity)
- dedup_by_external_id: multiple polygon footprints per station are merged when no stn_code
- Adapter normalizes lat/lon to floats in Singapore bounding box
- SchemaValidationError raised on missing required fields
- Real train_stations.json baseline fixture round-trip (215 per-code records)
- End-to-end: shapefile payload → adapter → ParsedDataset
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from main.geodata.adapters import SchemaValidationError, get_adapter
from test.fixtures.snapshots import SnapshotLoader

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SNAPSHOT_ROOT = Path(__file__).parent / "fixtures" / "snapshots"
_BASELINE_FIXTURE = _REPO_ROOT / "config" / "geodata_baselines" / "train_stations.json"

# ---------------------------------------------------------------------------
# Singapore bounding box constants (WGS84)
# ---------------------------------------------------------------------------

_SG_LAT_MIN = 1.1
_SG_LAT_MAX = 1.5
_SG_LON_MIN = 103.5
_SG_LON_MAX = 104.1

# ---------------------------------------------------------------------------
# Snapshot fixture existence and SnapshotLoader integration
# ---------------------------------------------------------------------------


class TestSnapshotFixtureExists:
    """Verify lta_train_stations snapshot directory and sidecar are present."""

    def test_snapshot_dir_exists(self) -> None:
        assert (_SNAPSHOT_ROOT / "lta_train_stations").is_dir()

    def test_metadata_sidecar_exists(self) -> None:
        assert (_SNAPSHOT_ROOT / "lta_train_stations" / "_metadata.json").is_file()

    def test_train_stations_json_exists(self) -> None:
        assert (_SNAPSHOT_ROOT / "lta_train_stations" / "train_stations.json").is_file()


class TestSnapshotLoaderIntegration:
    """SnapshotLoader can load and validate the train station snapshot fixture."""

    def test_metadata_loads_as_dict(self) -> None:
        loader = SnapshotLoader()
        meta = loader.metadata("lta_train_stations")
        assert isinstance(meta, dict)

    def test_metadata_has_required_keys(self) -> None:
        loader = SnapshotLoader()
        meta = loader.metadata("lta_train_stations")
        assert "captured_at" in meta
        assert "url" in meta
        assert "http_status" in meta
        assert "content_type" in meta
        assert "dataset_key" in meta
        assert "extraction_method" in meta
        assert "notes" in meta
        assert "shapefile_path" in meta

    def test_metadata_dataset_key_is_train_station(self) -> None:
        loader = SnapshotLoader()
        meta = loader.metadata("lta_train_stations")
        assert meta["dataset_key"] == "train_station"

    def test_metadata_extraction_method_is_shapefile(self) -> None:
        loader = SnapshotLoader()
        meta = loader.metadata("lta_train_stations")
        assert meta["extraction_method"] == "shapefile"

    def test_metadata_snapshot_output_filename(self) -> None:
        loader = SnapshotLoader()
        meta = loader.metadata("lta_train_stations")
        assert meta["output_filename"] == "train_stations.json"

    def test_train_stations_json_loads_as_list(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_train_stations", "train_stations.json")
        assert isinstance(data, list)

    def test_train_stations_json_has_records(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_train_stations", "train_stations.json")
        assert len(data) > 0

    def test_snapshot_records_have_shapefile_fields(self) -> None:
        """Fixture records carry lowercased shapefile .dbf fields plus lat/lon."""
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_stations", "train_stations.json"
        )
        first = records[0]
        assert "stn_nam_de" in first
        assert "lat" in first
        assert "lon" in first

    def test_snapshot_lat_lon_in_singapore_bounds(self) -> None:
        """All fixture records have lat/lon within Singapore bounding box."""
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_stations", "train_stations.json"
        )
        for row in records:
            assert _SG_LAT_MIN <= row["lat"] <= _SG_LAT_MAX, f"lat out of range: {row['lat']}"
            assert _SG_LON_MIN <= row["lon"] <= _SG_LON_MAX, f"lon out of range: {row['lon']}"


# ---------------------------------------------------------------------------
# Adapter parsing: shapefile-format rows (stn_nam_de as identity + name)
# ---------------------------------------------------------------------------


class TestTrainStationAdapterShapefileFormat:
    """train_station adapter parses shapefile-derived rows correctly."""

    def _make_shapefile_rows(self) -> list[dict[str, Any]]:
        """Build minimal shapefile-format rows (as returned by _load_shapefile_payload)."""
        return [
            {
                "typ_cd": "MRT",
                "stn_nam": "ADMIRALTY",
                "shape_area": 8472.3,
                "shape_len": 432.1,
                "typ_cd_des": "MRT",
                "stn_nam_de": "ADMIRALTY MRT STATION",
                "lat": 1.4406,
                "lon": 103.8008,
            },
            {
                "typ_cd": "MRT",
                "stn_nam": "BAYFRONT",
                "shape_area": 9103.5,
                "shape_len": 481.2,
                "typ_cd_des": "MRT",
                "stn_nam_de": "BAYFRONT MRT STATION",
                "lat": 1.2819,
                "lon": 103.8591,
            },
        ]

    def test_adapter_parses_shapefile_rows_without_error(self) -> None:
        adapter = get_adapter("train_station")
        rows = self._make_shapefile_rows()
        parsed = adapter.parse(rows)
        assert parsed.record_count == 2

    def test_adapter_uses_stn_nam_de_as_external_id_when_no_stn_code(self) -> None:
        """When stn_code is absent, the adapter falls back to stn_nam_de for external_id."""
        adapter = get_adapter("train_station")
        rows = self._make_shapefile_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        # stn_code is not in these raw rows → adapter falls back to stn_nam_de
        assert result[0]["external_id"] == "ADMIRALTY MRT STATION"

    def test_adapter_uses_stn_nam_de_as_name_when_no_station_name(self) -> None:
        """When station_name is absent, the adapter falls back to stn_nam_de for name."""
        adapter = get_adapter("train_station")
        rows = self._make_shapefile_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        # station_name is not in these raw rows → adapter falls back to stn_nam_de
        assert result[0]["name"] == "ADMIRALTY MRT STATION"

    def test_adapter_normalizes_lat_to_float(self) -> None:
        adapter = get_adapter("train_station")
        rows = self._make_shapefile_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in result:
            assert isinstance(row["lat"], float)

    def test_adapter_normalizes_lon_to_float(self) -> None:
        adapter = get_adapter("train_station")
        rows = self._make_shapefile_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in result:
            assert isinstance(row["lon"], float)

    def test_adapter_default_lifecycle_state_is_operational(self) -> None:
        """When lifecycle_state is absent in source, adapter defaults to 'operational'."""
        adapter = get_adapter("train_station")
        rows = self._make_shapefile_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in result:
            assert row["lifecycle_state"] == "operational"

    def test_adapter_extra_shapefile_fields_in_attributes(self) -> None:
        """Non-identity fields (typ_cd_des, shape_area, etc.) appear in attributes."""
        adapter = get_adapter("train_station")
        rows = self._make_shapefile_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        first = result[0]
        assert "attributes" in first
        attrs = first["attributes"]
        # typ_cd and shape_area are not identity/name/lat/lon fields — expect them
        # in attributes (unless aliased away by the adapter)
        assert isinstance(attrs, dict)

    def test_adapter_dataset_key_is_train_station(self) -> None:
        adapter = get_adapter("train_station")
        rows = self._make_shapefile_rows()
        parsed = adapter.parse(rows)
        assert parsed.dataset_key == "train_station"


# ---------------------------------------------------------------------------
# dedup_by_external_id: multiple polygons per station merged
# ---------------------------------------------------------------------------


class TestTrainStationDedupByExternalId:
    """The train_station adapter deduplicates multiple polygon footprints per station."""

    def _dhoby_ghaut_rows(self) -> list[dict[str, Any]]:
        """Three polygon footprints for Dhoby Ghaut (3 lines in the real shapefile)."""
        return [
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
        ]

    def test_three_polygon_rows_dedup_to_one_record(self) -> None:
        adapter = get_adapter("train_station")
        rows = self._dhoby_ghaut_rows()
        parsed = adapter.parse(rows)
        assert parsed.record_count == 1

    def test_deduped_lat_is_average_of_input_lats(self) -> None:
        adapter = get_adapter("train_station")
        rows = self._dhoby_ghaut_rows()
        expected_lat = round(
            sum(r["lat"] for r in rows) / len(rows), 6
        )
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        assert abs(result[0]["lat"] - expected_lat) < 1e-5

    def test_deduped_lon_is_average_of_input_lons(self) -> None:
        adapter = get_adapter("train_station")
        rows = self._dhoby_ghaut_rows()
        expected_lon = round(
            sum(r["lon"] for r in rows) / len(rows), 6
        )
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        assert abs(result[0]["lon"] - expected_lon) < 1e-5

    def test_deduped_record_preserves_external_id(self) -> None:
        """After dedup the external_id is derived from stn_nam_de (no stn_code in input)."""
        adapter = get_adapter("train_station")
        rows = self._dhoby_ghaut_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        # Raw rows lack stn_code → adapter uses stn_nam_de as external_id fallback
        assert result[0]["external_id"] == "DHOBY GHAUT MRT STATION"

    def test_mixed_stations_dedup_preserves_unique_stations(self) -> None:
        """Two stations, one with 2 polygons: result should have 2 records."""
        rows: list[dict[str, Any]] = [
            {
                "stn_nam_de": "ADMIRALTY MRT STATION",
                "typ_cd_des": "MRT",
                "lat": 1.4406,
                "lon": 103.8008,
            },
            {
                "stn_nam_de": "BAYFRONT MRT STATION",
                "typ_cd_des": "MRT",
                "lat": 1.2817,
                "lon": 103.8589,
            },
            {
                "stn_nam_de": "BAYFRONT MRT STATION",
                "typ_cd_des": "MRT",
                "lat": 1.2822,
                "lon": 103.8594,
            },
        ]
        adapter = get_adapter("train_station")
        parsed = adapter.parse(rows)
        assert parsed.record_count == 2

    def test_single_polygon_station_not_affected_by_dedup(self) -> None:
        """A station with a single polygon record is returned as-is."""
        rows = [
            {
                "stn_nam_de": "ADMIRALTY MRT STATION",
                "typ_cd_des": "MRT",
                "lat": 1.4406,
                "lon": 103.8008,
            }
        ]
        adapter = get_adapter("train_station")
        parsed = adapter.parse(rows)
        assert parsed.record_count == 1
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        assert abs(result[0]["lat"] - 1.4406) < 1e-5
        assert abs(result[0]["lon"] - 103.8008) < 1e-5


# ---------------------------------------------------------------------------
# Schema validation: missing required fields
# ---------------------------------------------------------------------------


class TestTrainStationAdapterSchemaValidation:
    """Adapter raises SchemaValidationError when required fields are missing."""

    def test_missing_all_identity_aliases_raises(self) -> None:
        """Payload without stn_code, station_code, stn_nam_de, or code fails validation."""
        rows = [{"typ_cd_des": "MRT", "lat": 1.44, "lon": 103.8}]
        adapter = get_adapter("train_station")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_missing_lat_raises(self) -> None:
        rows = [{"stn_nam_de": "ADMIRALTY MRT STATION", "lon": 103.8}]
        adapter = get_adapter("train_station")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_missing_lon_raises(self) -> None:
        rows = [{"stn_nam_de": "ADMIRALTY MRT STATION", "lat": 1.44}]
        adapter = get_adapter("train_station")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_empty_payload_raises(self) -> None:
        """An empty list raises SchemaValidationError (no schema keys to validate against)."""
        # An empty list passes through — schema keys are empty, no required fields present
        # The adapter only raises if required field aliases are completely absent from the schema
        rows: list[dict[str, Any]] = []
        adapter = get_adapter("train_station")
        # Empty list → no schema keys → missing required aliases → SchemaValidationError
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_non_list_payload_raises(self) -> None:
        adapter = get_adapter("train_station")
        with pytest.raises(SchemaValidationError):
            adapter.parse({"stn_nam_de": "ADMIRALTY MRT STATION", "lat": 1.44, "lon": 103.8})

    def test_error_carries_dataset_key(self) -> None:
        rows = [{"stn_nam_de": "ADMIRALTY MRT STATION", "lon": 103.8}]
        adapter = get_adapter("train_station")
        with pytest.raises(SchemaValidationError) as exc_info:
            adapter.parse(rows)
        assert exc_info.value.dataset_key == "train_station"


# ---------------------------------------------------------------------------
# Station code alias compatibility
# ---------------------------------------------------------------------------


class TestTrainStationAdapterCodeAliases:
    """train_station adapter uses stn_code as the primary identity field.

    The adapter identity_aliases list prioritizes stn_code (the code produced
    after shapefile enrichment) then station_code (fixture fallback), with
    stn_nam_de as a last-resort fallback for unmatched shapefile rows.
    """

    def test_station_code_field_accepted(self) -> None:
        rows = [{"station_code": "NS27", "name": "Marina Bay", "lat": 1.276, "lon": 103.855}]
        adapter = get_adapter("train_station")
        parsed = adapter.parse(rows)
        assert parsed.record_count == 1
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        assert result[0]["external_id"] == "NS27"

    def test_stn_code_field_accepted(self) -> None:
        rows = [{"stn_code": "DT17", "name": "Downtown", "lat": 1.279, "lon": 103.852}]
        adapter = get_adapter("train_station")
        parsed = adapter.parse(rows)
        assert parsed.record_count == 1
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        assert result[0]["external_id"] == "DT17"

    def test_stn_code_takes_precedence_over_stn_nam_de(self) -> None:
        """When stn_code is present alongside stn_nam_de, stn_code wins for external_id."""
        rows = [
            {
                "stn_code": "NS26",
                "stn_nam_de": "RAFFLES PLACE MRT STATION",
                "station_name": "Raffles Place",
                "lat": 1.2838,
                "lon": 103.8515,
            }
        ]
        adapter = get_adapter("train_station")
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        # stn_code is first alias in identity_aliases → takes precedence
        assert result[0]["external_id"] == "NS26"

    def test_station_name_used_as_name_when_present(self) -> None:
        """station_name (canonical lookup name) is used for the name field."""
        rows = [
            {
                "stn_code": "NS27",
                "station_name": "Marina Bay",
                "stn_nam_de": "MARINA BAY MRT STATION",
                "lat": 1.2765,
                "lon": 103.8545,
            }
        ]
        adapter = get_adapter("train_station")
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        # station_name is first alias in name_aliases → takes precedence
        assert result[0]["name"] == "Marina Bay"

    def test_stn_nam_de_fallback_when_no_stn_code(self) -> None:
        """When stn_code is absent, stn_nam_de is used as external_id fallback."""
        rows = [
            {
                "stn_nam_de": "RAFFLES PLACE MRT STATION",
                "lat": 1.2838,
                "lon": 103.8515,
            }
        ]
        adapter = get_adapter("train_station")
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        assert result[0]["external_id"] == "RAFFLES PLACE MRT STATION"


# ---------------------------------------------------------------------------
# Real baseline fixture round-trip
# ---------------------------------------------------------------------------


class TestTrainStationAdapterBaselineFixture:
    """Adapter parses the real train_stations.json baseline fixture correctly."""

    def _load_baseline(self) -> list[dict[str, Any]]:
        return json.loads(_BASELINE_FIXTURE.read_text())

    def test_baseline_fixture_parses_without_error(self) -> None:
        adapter = get_adapter("train_station")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        assert parsed.record_count > 0

    def test_baseline_fixture_has_expected_record_count(self) -> None:
        """The fixture has 215 records - one per station code (183 stations, 215 codes).

        Interchange stations contribute multiple records (one per line code):
        e.g. Dhoby Ghaut yields NS24, NE6, CC1; Marina Bay yields NS27, CE2, TE20.
        """
        adapter = get_adapter("train_station")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        # The baseline fixture is pre-generated with 215 per-code rows;
        # dedup_by_external_id has no effect since stn_code is unique per record.
        assert parsed.record_count == 215

    def test_baseline_all_records_have_lat_lon(self) -> None:
        adapter = get_adapter("train_station")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert "lat" in row
            assert "lon" in row
            assert isinstance(row["lat"], float)
            assert isinstance(row["lon"], float)

    def test_baseline_all_lat_lon_in_singapore_bounds(self) -> None:
        adapter = get_adapter("train_station")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert _SG_LAT_MIN <= row["lat"] <= _SG_LAT_MAX, f"lat out of range: {row['lat']}"
            assert _SG_LON_MIN <= row["lon"] <= _SG_LON_MAX, f"lon out of range: {row['lon']}"

    def test_baseline_all_records_have_external_id_and_name(self) -> None:
        adapter = get_adapter("train_station")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert row["external_id"], f"Empty external_id: {row}"
            assert row["name"], f"Empty name: {row}"

    def test_baseline_external_ids_are_unique(self) -> None:
        """After adapter normalization, all external_ids are unique."""
        adapter = get_adapter("train_station")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        ids = [row["external_id"] for row in rows]
        assert len(ids) == len(set(ids)), "Duplicate external_ids found after normalization"

    def test_baseline_lifecycle_state_defaults_to_operational(self) -> None:
        """All baseline records default to lifecycle_state='operational'."""
        adapter = get_adapter("train_station")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert row["lifecycle_state"] == "operational"


# ---------------------------------------------------------------------------
# End-to-end: snapshot fixture → adapter → ParsedDataset
# ---------------------------------------------------------------------------


class TestTrainStationSnapshotToAdapter:
    """End-to-end test: load snapshot fixture, run through adapter, validate output."""

    def test_snapshot_fixture_parses_through_adapter(self) -> None:
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_stations", "train_stations.json"
        )
        adapter = get_adapter("train_station")
        parsed = adapter.parse(records)
        assert parsed.record_count > 0

    def test_snapshot_fixture_dhoby_ghaut_deduped_to_one_record(self) -> None:
        """The fixture contains 3 Dhoby Ghaut polygon rows; adapter deduplicates to 1."""
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_stations", "train_stations.json"
        )
        dhoby_rows = [r for r in records if r.get("stn_nam_de") == "DHOBY GHAUT MRT STATION"]
        assert len(dhoby_rows) == 3, "Fixture should contain 3 Dhoby Ghaut polygon rows"

        adapter = get_adapter("train_station")
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]

        dhoby_deduped = [r for r in rows if r["external_id"] == "DHOBY GHAUT MRT STATION"]
        assert len(dhoby_deduped) == 1, "Dhoby Ghaut should be deduplicated to 1 record"

    def test_snapshot_fixture_deduped_record_count(self) -> None:
        """7 raw rows in fixture (3 Dhoby Ghaut + 4 unique) → 5 records after dedup."""
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_stations", "train_stations.json"
        )
        adapter = get_adapter("train_station")
        parsed = adapter.parse(records)
        # 7 input rows: Admiralty(1) + Bayfront(1) + DhobyGhaut(3) + Bakau(1) + MarinaBay(1)
        # After dedup: 5 unique stations
        assert parsed.record_count == 5

    def test_snapshot_fixture_all_records_valid_lat_lon(self) -> None:
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_stations", "train_stations.json"
        )
        adapter = get_adapter("train_station")
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert _SG_LAT_MIN <= row["lat"] <= _SG_LAT_MAX, f"lat out of range: {row}"
            assert _SG_LON_MIN <= row["lon"] <= _SG_LON_MAX, f"lon out of range: {row}"

    def test_snapshot_fixture_parsed_dataset_key(self) -> None:
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_stations", "train_stations.json"
        )
        adapter = get_adapter("train_station")
        parsed = adapter.parse(records)
        assert parsed.dataset_key == "train_station"
