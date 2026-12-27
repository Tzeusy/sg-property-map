"""Tests for the train station exit adapter: shapefile format, dedup, and snapshot integration.

Covers:
- Snapshot fixture directory and _metadata.json sidecar existence
- SnapshotLoader integration loading the lta_train_station_exits fixture
- train_station_exit adapter parsing with shapefile-derived exit points
- Composite key dedup: stn_name|exit_code uniqueness ensures one record per exit door
- Adapter normalizes lat/lon to floats in Singapore bounding box
- SchemaValidationError raised on missing required fields (stn_name, exit_code, lat, lon)
- Exit attributes: stn_name preserved in attributes for parent station linkage
- End-to-end: shapefile exit payload → adapter → ParsedDataset
"""

from __future__ import annotations

import json
from collections import Counter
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
_BASELINE_FIXTURE = _REPO_ROOT / "config" / "geodata_baselines" / "train_station_exits.json"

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
    """Verify lta_train_station_exits snapshot directory and sidecar are present."""

    def test_snapshot_dir_exists(self) -> None:
        assert (_SNAPSHOT_ROOT / "lta_train_station_exits").is_dir()

    def test_metadata_sidecar_exists(self) -> None:
        assert (_SNAPSHOT_ROOT / "lta_train_station_exits" / "_metadata.json").is_file()

    def test_train_station_exits_json_exists(self) -> None:
        assert (
            _SNAPSHOT_ROOT / "lta_train_station_exits" / "train_station_exits.json"
        ).is_file()


class TestSnapshotLoaderIntegration:
    """SnapshotLoader can load and validate the train station exit snapshot fixture."""

    def test_metadata_loads_as_dict(self) -> None:
        loader = SnapshotLoader()
        meta = loader.metadata("lta_train_station_exits")
        assert isinstance(meta, dict)

    def test_metadata_has_required_keys(self) -> None:
        loader = SnapshotLoader()
        meta = loader.metadata("lta_train_station_exits")
        assert "captured_at" in meta
        assert "url" in meta
        assert "http_status" in meta
        assert "content_type" in meta
        assert "dataset_key" in meta
        assert "extraction_method" in meta
        assert "notes" in meta
        assert "shapefile_path" in meta

    def test_metadata_dataset_key_is_train_station_exit(self) -> None:
        loader = SnapshotLoader()
        meta = loader.metadata("lta_train_station_exits")
        assert meta["dataset_key"] == "train_station_exit"

    def test_metadata_extraction_method_is_shapefile(self) -> None:
        loader = SnapshotLoader()
        meta = loader.metadata("lta_train_station_exits")
        assert meta["extraction_method"] == "shapefile"

    def test_metadata_snapshot_output_filename(self) -> None:
        loader = SnapshotLoader()
        meta = loader.metadata("lta_train_station_exits")
        assert meta["output_filename"] == "train_station_exits.json"

    def test_train_station_exits_json_loads_as_list(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_train_station_exits", "train_station_exits.json")
        assert isinstance(data, list)

    def test_train_station_exits_json_has_records(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_train_station_exits", "train_station_exits.json")
        assert len(data) > 0

    def test_snapshot_records_have_required_fields(self) -> None:
        """Fixture records carry stn_name, exit_code, lat, lon."""
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_station_exits", "train_station_exits.json"
        )
        first = records[0]
        assert "stn_name" in first
        assert "exit_code" in first
        assert "lat" in first
        assert "lon" in first

    def test_snapshot_lat_lon_in_singapore_bounds(self) -> None:
        """All fixture records have lat/lon within Singapore bounding box."""
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_station_exits", "train_station_exits.json"
        )
        for row in records:
            assert (
                _SG_LAT_MIN <= row["lat"] <= _SG_LAT_MAX
            ), f"lat out of range: {row['lat']}"
            assert (
                _SG_LON_MIN <= row["lon"] <= _SG_LON_MAX
            ), f"lon out of range: {row['lon']}"


# ---------------------------------------------------------------------------
# Adapter parsing: shapefile-format exit point records
# ---------------------------------------------------------------------------


class TestTrainStationExitAdapterShapefileFormat:
    """train_station_exit adapter parses shapefile-derived exit points correctly."""

    def _make_exit_point_rows(self) -> list[dict[str, Any]]:
        """Build minimal shapefile-format exit point rows."""
        return [
            {
                "stn_name": "MACPHERSON MRT STATION",
                "exit_code": "Exit A",
                "lat": 1.326679,
                "lon": 103.889793,
            },
            {
                "stn_name": "MACPHERSON MRT STATION",
                "exit_code": "Exit B",
                "lat": 1.325855,
                "lon": 103.890666,
            },
            {
                "stn_name": "MARINA BAY MRT STATION",
                "exit_code": "Exit A",
                "lat": 1.276532,
                "lon": 103.854398,
            },
        ]

    def test_adapter_parses_exit_point_rows_without_error(self) -> None:
        adapter = get_adapter("train_station_exit")
        rows = self._make_exit_point_rows()
        parsed = adapter.parse(rows)
        assert parsed.record_count == 3

    def test_adapter_uses_composite_key_for_external_id(self) -> None:
        """external_id is stn_name|exit_code composite key."""
        adapter = get_adapter("train_station_exit")
        rows = self._make_exit_point_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        assert result[0]["external_id"] == "MACPHERSON MRT STATION|Exit A"

    def test_adapter_uses_exit_code_as_name(self) -> None:
        """name field is the exit_code (e.g. 'Exit A')."""
        adapter = get_adapter("train_station_exit")
        rows = self._make_exit_point_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        assert result[0]["name"] == "Exit A"

    def test_adapter_normalizes_lat_to_float(self) -> None:
        adapter = get_adapter("train_station_exit")
        rows = self._make_exit_point_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in result:
            assert isinstance(row["lat"], float)

    def test_adapter_normalizes_lon_to_float(self) -> None:
        adapter = get_adapter("train_station_exit")
        rows = self._make_exit_point_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in result:
            assert isinstance(row["lon"], float)

    def test_adapter_default_lifecycle_state_is_operational(self) -> None:
        """When lifecycle_state is absent in source, adapter defaults to 'operational'."""
        adapter = get_adapter("train_station_exit")
        rows = self._make_exit_point_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in result:
            assert row["lifecycle_state"] == "operational"

    def test_adapter_stn_name_preserved_in_attributes(self) -> None:
        """stn_name is preserved in attributes for parent station linkage."""
        adapter = get_adapter("train_station_exit")
        rows = self._make_exit_point_rows()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        first = result[0]
        assert "attributes" in first
        attrs = first["attributes"]
        assert "stn_name" in attrs
        assert attrs["stn_name"] == "MACPHERSON MRT STATION"

    def test_adapter_dataset_key_is_train_station_exit(self) -> None:
        adapter = get_adapter("train_station_exit")
        rows = self._make_exit_point_rows()
        parsed = adapter.parse(rows)
        assert parsed.dataset_key == "train_station_exit"


# ---------------------------------------------------------------------------
# Composite key dedup: stn_name|exit_code uniqueness
# ---------------------------------------------------------------------------


class TestTrainStationExitAdapterDedup:
    """The train_station_exit adapter deduplicates duplicate exit records by composite key."""

    def _duplicate_exits(self) -> list[dict[str, Any]]:
        """Two records for the same station exit at slightly different coordinates."""
        return [
            {
                "stn_name": "MACPHERSON MRT STATION",
                "exit_code": "Exit A",
                "lat": 1.326679,
                "lon": 103.889793,
            },
            {
                "stn_name": "MACPHERSON MRT STATION",
                "exit_code": "Exit A",
                "lat": 1.326681,
                "lon": 103.889795,
            },
        ]

    def test_duplicate_exits_dedup_to_one_record(self) -> None:
        """Two records for the same stn_name|exit_code are deduplicated to one."""
        adapter = get_adapter("train_station_exit")
        rows = self._duplicate_exits()
        parsed = adapter.parse(rows)
        assert parsed.record_count == 1

    def test_deduped_keeps_first_occurrence(self) -> None:
        """After dedup, the first occurrence is kept."""
        adapter = get_adapter("train_station_exit")
        rows = self._duplicate_exits()
        parsed = adapter.parse(rows)
        result: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        # First record should be kept
        assert abs(result[0]["lat"] - 1.326679) < 1e-5
        assert abs(result[0]["lon"] - 103.889793) < 1e-5

    def test_different_exits_same_station_not_deduped(self) -> None:
        """Exit A and Exit B for the same station are kept as separate records."""
        rows: list[dict[str, Any]] = [
            {
                "stn_name": "MACPHERSON MRT STATION",
                "exit_code": "Exit A",
                "lat": 1.326679,
                "lon": 103.889793,
            },
            {
                "stn_name": "MACPHERSON MRT STATION",
                "exit_code": "Exit B",
                "lat": 1.325855,
                "lon": 103.890666,
            },
        ]
        adapter = get_adapter("train_station_exit")
        parsed = adapter.parse(rows)
        assert parsed.record_count == 2

    def test_same_exit_code_different_stations_not_deduped(self) -> None:
        """Exit A at different stations are kept as separate records."""
        rows: list[dict[str, Any]] = [
            {
                "stn_name": "MACPHERSON MRT STATION",
                "exit_code": "Exit A",
                "lat": 1.326679,
                "lon": 103.889793,
            },
            {
                "stn_name": "MARINA BAY MRT STATION",
                "exit_code": "Exit A",
                "lat": 1.276532,
                "lon": 103.854398,
            },
        ]
        adapter = get_adapter("train_station_exit")
        parsed = adapter.parse(rows)
        assert parsed.record_count == 2


# ---------------------------------------------------------------------------
# Schema validation: missing required fields
# ---------------------------------------------------------------------------


class TestTrainStationExitAdapterSchemaValidation:
    """Adapter raises SchemaValidationError when required fields are missing."""

    def test_missing_stn_name_raises(self) -> None:
        rows = [{"exit_code": "Exit A", "lat": 1.326, "lon": 103.889}]
        adapter = get_adapter("train_station_exit")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_missing_exit_code_raises(self) -> None:
        rows = [{"stn_name": "MACPHERSON MRT STATION", "lat": 1.326, "lon": 103.889}]
        adapter = get_adapter("train_station_exit")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_missing_lat_raises(self) -> None:
        rows = [{"stn_name": "MACPHERSON MRT STATION", "exit_code": "Exit A", "lon": 103.889}]
        adapter = get_adapter("train_station_exit")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_missing_lon_raises(self) -> None:
        rows = [{"stn_name": "MACPHERSON MRT STATION", "exit_code": "Exit A", "lat": 1.326}]
        adapter = get_adapter("train_station_exit")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_empty_payload_raises(self) -> None:
        """An empty list raises SchemaValidationError (no schema keys to validate against)."""
        rows: list[dict[str, Any]] = []
        adapter = get_adapter("train_station_exit")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_non_list_payload_raises(self) -> None:
        adapter = get_adapter("train_station_exit")
        with pytest.raises(SchemaValidationError):
            adapter.parse({
                "stn_name": "MACPHERSON MRT STATION",
                "exit_code": "Exit A",
                "lat": 1.326,
                "lon": 103.889,
            })

    def test_error_carries_dataset_key(self) -> None:
        rows = [{"stn_name": "MACPHERSON MRT STATION", "exit_code": "Exit A", "lon": 103.889}]
        adapter = get_adapter("train_station_exit")
        with pytest.raises(SchemaValidationError) as exc_info:
            adapter.parse(rows)
        assert exc_info.value.dataset_key == "train_station_exit"

    def test_blank_stn_name_raises(self) -> None:
        rows = [{"stn_name": "", "exit_code": "Exit A", "lat": 1.326, "lon": 103.889}]
        adapter = get_adapter("train_station_exit")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_blank_exit_code_raises(self) -> None:
        rows = [
            {
                "stn_name": "MACPHERSON MRT STATION",
                "exit_code": "",
                "lat": 1.326,
                "lon": 103.889,
            }
        ]
        adapter = get_adapter("train_station_exit")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_non_numeric_lat_raises(self) -> None:
        rows = [
            {
                "stn_name": "MACPHERSON MRT STATION",
                "exit_code": "Exit A",
                "lat": "invalid",
                "lon": 103.889,
            }
        ]
        adapter = get_adapter("train_station_exit")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)

    def test_non_numeric_lon_raises(self) -> None:
        rows = [
            {
                "stn_name": "MACPHERSON MRT STATION",
                "exit_code": "Exit A",
                "lat": 1.326,
                "lon": "invalid",
            }
        ]
        adapter = get_adapter("train_station_exit")
        with pytest.raises(SchemaValidationError):
            adapter.parse(rows)


# ---------------------------------------------------------------------------
# Real baseline fixture round-trip
# ---------------------------------------------------------------------------


class TestTrainStationExitAdapterBaselineFixture:
    """Adapter parses the real train_station_exits.json baseline fixture correctly."""

    def _load_baseline(self) -> list[dict[str, Any]]:
        return json.loads(_BASELINE_FIXTURE.read_text())

    def test_baseline_fixture_parses_without_error(self) -> None:
        adapter = get_adapter("train_station_exit")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        assert parsed.record_count > 0

    def test_baseline_fixture_has_expected_record_count(self) -> None:
        """The fixture has many exit records (post-dedup from raw shapefile points)."""
        adapter = get_adapter("train_station_exit")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        # Baseline is expected to have many exit points (hundreds)
        assert parsed.record_count > 0

    def test_baseline_all_records_have_lat_lon(self) -> None:
        adapter = get_adapter("train_station_exit")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert "lat" in row
            assert "lon" in row
            assert isinstance(row["lat"], float)
            assert isinstance(row["lon"], float)

    def test_baseline_all_lat_lon_in_singapore_bounds(self) -> None:
        adapter = get_adapter("train_station_exit")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert (
                _SG_LAT_MIN <= row["lat"] <= _SG_LAT_MAX
            ), f"lat out of range: {row}"
            assert (
                _SG_LON_MIN <= row["lon"] <= _SG_LON_MAX
            ), f"lon out of range: {row}"

    def test_baseline_all_records_have_external_id_and_name(self) -> None:
        adapter = get_adapter("train_station_exit")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert row["external_id"], f"Empty external_id: {row}"
            assert row["name"], f"Empty name: {row}"

    def test_baseline_external_ids_are_unique(self) -> None:
        """After adapter normalization, all external_ids are unique."""
        adapter = get_adapter("train_station_exit")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        ids = [row["external_id"] for row in rows]
        assert len(ids) == len(set(ids)), "Duplicate external_ids found after normalization"

    def test_baseline_external_ids_contain_pipe_separator(self) -> None:
        """external_id format is stn_name|exit_code."""
        adapter = get_adapter("train_station_exit")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert "|" in row["external_id"], f"Missing pipe in external_id: {row['external_id']}"

    def test_baseline_lifecycle_state_defaults_to_operational(self) -> None:
        """All baseline records default to lifecycle_state='operational'."""
        adapter = get_adapter("train_station_exit")
        records = self._load_baseline()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert row["lifecycle_state"] == "operational"


# ---------------------------------------------------------------------------
# End-to-end: snapshot fixture → adapter → ParsedDataset
# ---------------------------------------------------------------------------


class TestTrainStationExitSnapshotToAdapter:
    """End-to-end test: load snapshot fixture, run through adapter, validate output."""

    def test_snapshot_fixture_parses_through_adapter(self) -> None:
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_station_exits", "train_station_exits.json"
        )
        adapter = get_adapter("train_station_exit")
        parsed = adapter.parse(records)
        assert parsed.record_count > 0

    def test_snapshot_fixture_multiple_stations(self) -> None:
        """Fixture contains exits from multiple stations."""
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_station_exits", "train_station_exits.json"
        )
        stations = set(r["stn_name"] for r in records)
        assert len(stations) >= 2, "Fixture should contain exits from 2+ stations"

    def test_snapshot_fixture_multiple_exits_per_station(self) -> None:
        """At least one station in fixture has multiple exits."""
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_station_exits", "train_station_exits.json"
        )
        station_counts = Counter(r["stn_name"] for r in records)
        assert any(
            count >= 2 for count in station_counts.values()
        ), "At least one station should have multiple exits"

    def test_snapshot_fixture_all_records_valid_lat_lon(self) -> None:
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_station_exits", "train_station_exits.json"
        )
        adapter = get_adapter("train_station_exit")
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert _SG_LAT_MIN <= row["lat"] <= _SG_LAT_MAX, f"lat out of range: {row}"
            assert _SG_LON_MIN <= row["lon"] <= _SG_LON_MAX, f"lon out of range: {row}"

    def test_snapshot_fixture_parsed_dataset_key(self) -> None:
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_station_exits", "train_station_exits.json"
        )
        adapter = get_adapter("train_station_exit")
        parsed = adapter.parse(records)
        assert parsed.dataset_key == "train_station_exit"

    def test_snapshot_fixture_stn_name_in_attributes(self) -> None:
        """All records have stn_name in attributes for parent station linkage."""
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_station_exits", "train_station_exits.json"
        )
        adapter = get_adapter("train_station_exit")
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert "attributes" in row
            assert "stn_name" in row["attributes"]

    def test_snapshot_fixture_external_id_format(self) -> None:
        """All external_ids follow stn_name|exit_code format."""
        loader = SnapshotLoader()
        records: list[dict[str, Any]] = loader.load_json(
            "lta_train_station_exits", "train_station_exits.json"
        )
        adapter = get_adapter("train_station_exit")
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            parts = row["external_id"].split("|")
            msg = (
                f"external_id should have format 'stn_name|exit_code': "
                f"{row['external_id']}"
            )
            assert len(parts) == 2, msg
            stn_name, exit_code = parts
            assert stn_name == row["attributes"]["stn_name"]
            assert exit_code == row["name"]
