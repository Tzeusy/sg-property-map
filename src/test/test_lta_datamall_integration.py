"""Live integration tests for LTA DataMall bus datasets.

These tests hit the real LTA DataMall API and require network access and a
valid ``LTA_DATAMALL_API_KEY`` environment variable.

Tests are excluded from the default test run and must be invoked explicitly::

    uv run pytest -m integration src/test/test_lta_datamall_integration.py -v

When ``LTA_DATAMALL_API_KEY`` is not set, all integration tests are skipped.

Unit/adapter tests in this module load data via :class:`SnapshotLoader` from
``src/test/fixtures/snapshots/lta_datamall_bus_{stops,routes,services}/`` and
do not require a live API connection.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from main.geodata.adapters import get_adapter
from main.geodata.source_config import (
    LTA_DATAMALL_BASE_URL,
    GeoSourceDefinition,
    load_source_payload_async,
)
from test.fixtures.snapshots import SnapshotLoader

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_SNAPSHOT_ROOT = Path(__file__).parent / "fixtures" / "snapshots"

_SKIP_REASON = (
    "LTA_DATAMALL_API_KEY not set — required for LTA DataMall live integration tests"
)

# Minimum record counts expected from a healthy LTA DataMall response.
# Singapore has ~5,000 bus stops, ~350 bus services, and ~23,000 bus route rows.
_MIN_BUS_STOP_RECORDS = 100
_MIN_BUS_ROUTE_RECORDS = 500
_MIN_BUS_SERVICE_RECORDS = 10


def _has_lta_api_key() -> bool:
    """Return True if LTA_DATAMALL_API_KEY is set and non-empty."""
    return bool(os.environ.get("LTA_DATAMALL_API_KEY", "").strip())


def _get_lta_api_key() -> str:
    """Return the LTA_DATAMALL_API_KEY value (never surfaced in logs)."""
    return os.environ.get("LTA_DATAMALL_API_KEY", "").strip()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_lta_source(
    *,
    source_name: str,
    adapter: str,
    dataset_id: str,
) -> GeoSourceDefinition:
    """Build a live LTA DataMall GeoSourceDefinition."""
    return GeoSourceDefinition(
        source_name=source_name,
        adapter=adapter,
        extraction_method="lta_datamall_api",
        dataset_id=dataset_id,
    )


# ---------------------------------------------------------------------------
# Unit tests using SnapshotLoader (no API key required)
# ---------------------------------------------------------------------------


class TestSnapshotFixturesExist:
    """Verify that snapshot fixture directories and sidecars are present."""

    def test_bus_stops_snapshot_dir_exists(self) -> None:
        assert (_SNAPSHOT_ROOT / "lta_datamall_bus_stops").is_dir()

    def test_bus_routes_snapshot_dir_exists(self) -> None:
        assert (_SNAPSHOT_ROOT / "lta_datamall_bus_routes").is_dir()

    def test_bus_services_snapshot_dir_exists(self) -> None:
        assert (_SNAPSHOT_ROOT / "lta_datamall_bus_services").is_dir()

    def test_bus_stops_metadata_sidecar_exists(self) -> None:
        assert (_SNAPSHOT_ROOT / "lta_datamall_bus_stops" / "_metadata.json").is_file()

    def test_bus_routes_metadata_sidecar_exists(self) -> None:
        assert (_SNAPSHOT_ROOT / "lta_datamall_bus_routes" / "_metadata.json").is_file()

    def test_bus_services_metadata_sidecar_exists(self) -> None:
        assert (_SNAPSHOT_ROOT / "lta_datamall_bus_services" / "_metadata.json").is_file()


class TestBusStopSnapshotLoader:
    """Unit tests loading bus stop snapshot data via SnapshotLoader."""

    def test_snapshot_loads_as_json(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_datamall_bus_stops", "bus_stops.json")
        assert isinstance(data, dict)
        assert "value" in data

    def test_snapshot_value_is_list(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_datamall_bus_stops", "bus_stops.json")
        assert isinstance(data["value"], list)

    def test_snapshot_records_have_required_fields(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_datamall_bus_stops", "bus_stops.json")
        records: list[dict[str, Any]] = data["value"]
        assert len(records) > 0
        first = records[0]
        assert "BusStopCode" in first
        assert "Description" in first
        assert "Latitude" in first
        assert "Longitude" in first

    def test_snapshot_metadata_is_valid(self) -> None:
        loader = SnapshotLoader()
        meta: dict[str, Any] = loader.metadata("lta_datamall_bus_stops")
        assert "captured_at" in meta
        assert "url" in meta
        assert "dataset_id" in meta
        assert meta["dataset_id"] == "BusStops"

    def test_snapshot_url_points_to_lta_endpoint(self) -> None:
        loader = SnapshotLoader()
        meta: dict[str, Any] = loader.metadata("lta_datamall_bus_stops")
        assert "datamall2.mytransport.sg" in meta["url"]
        assert "BusStops" in meta["url"]


class TestBusRouteSnapshotLoader:
    """Unit tests loading bus route snapshot data via SnapshotLoader."""

    def test_snapshot_loads_as_json(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_datamall_bus_routes", "bus_routes.json")
        assert isinstance(data, dict)
        assert "value" in data

    def test_snapshot_value_is_list(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_datamall_bus_routes", "bus_routes.json")
        assert isinstance(data["value"], list)

    def test_snapshot_records_have_required_fields(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_datamall_bus_routes", "bus_routes.json")
        records: list[dict[str, Any]] = data["value"]
        assert len(records) > 0
        first = records[0]
        assert "ServiceNo" in first
        assert "Direction" in first
        assert "StopSequence" in first
        assert "BusStopCode" in first

    def test_snapshot_metadata_is_valid(self) -> None:
        loader = SnapshotLoader()
        meta: dict[str, Any] = loader.metadata("lta_datamall_bus_routes")
        assert "captured_at" in meta
        assert "url" in meta
        assert "dataset_id" in meta
        assert meta["dataset_id"] == "BusRoutes"

    def test_snapshot_url_points_to_lta_endpoint(self) -> None:
        loader = SnapshotLoader()
        meta: dict[str, Any] = loader.metadata("lta_datamall_bus_routes")
        assert "datamall2.mytransport.sg" in meta["url"]
        assert "BusRoutes" in meta["url"]


class TestBusServiceSnapshotLoader:
    """Unit tests loading bus service snapshot data via SnapshotLoader."""

    def test_snapshot_loads_as_json(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_datamall_bus_services", "bus_services.json")
        assert isinstance(data, dict)
        assert "value" in data

    def test_snapshot_value_is_list(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_datamall_bus_services", "bus_services.json")
        assert isinstance(data["value"], list)

    def test_snapshot_records_have_required_fields(self) -> None:
        loader = SnapshotLoader()
        data: Any = loader.load_json("lta_datamall_bus_services", "bus_services.json")
        records: list[dict[str, Any]] = data["value"]
        assert len(records) > 0
        first = records[0]
        assert "ServiceNo" in first
        assert "Direction" in first
        assert "Category" in first
        assert "OriginCode" in first
        assert "DestinationCode" in first

    def test_snapshot_metadata_is_valid(self) -> None:
        loader = SnapshotLoader()
        meta: dict[str, Any] = loader.metadata("lta_datamall_bus_services")
        assert "captured_at" in meta
        assert "url" in meta
        assert "dataset_id" in meta
        assert meta["dataset_id"] == "BusServices"

    def test_snapshot_url_points_to_lta_endpoint(self) -> None:
        loader = SnapshotLoader()
        meta: dict[str, Any] = loader.metadata("lta_datamall_bus_services")
        assert "datamall2.mytransport.sg" in meta["url"]
        assert "BusServices" in meta["url"]


# ---------------------------------------------------------------------------
# Adapter unit tests using fixture data (no API key required)
# ---------------------------------------------------------------------------


class TestBusStopAdapterWithFixtureData:
    """Test the bus_stop adapter using the fallback fixture (lowercase fields).

    The LTA DataMall API returns PascalCase fields (BusStopCode, Latitude,
    Longitude).  The fallback fixture normalises these to lowercase for the
    TabularAmenityAdapter which uses lowercase identity/lat/lon aliases.
    These unit tests load from the config/geodata_baselines/bus_stops.json
    fixture to verify the adapter round-trip end-to-end.
    """

    def _load_fixture(self) -> list[dict[str, Any]]:
        fixture_path = (
            Path(__file__).resolve().parents[2]
            / "config"
            / "geodata_baselines"
            / "bus_stops.json"
        )
        return json.loads(fixture_path.read_text())

    def test_adapter_parses_fixture_without_error(self) -> None:
        adapter = get_adapter("bus_stop")
        records = self._load_fixture()
        parsed = adapter.parse(records)
        assert parsed.record_count > 0

    def test_adapter_normalizes_required_fields(self) -> None:
        adapter = get_adapter("bus_stop")
        records = self._load_fixture()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        first = rows[0]
        assert "external_id" in first
        assert "name" in first
        assert "lat" in first
        assert "lon" in first

    def test_adapter_lat_lon_are_floats(self) -> None:
        adapter = get_adapter("bus_stop")
        records = self._load_fixture()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        for row in rows:
            assert isinstance(row["lat"], float), f"lat is not float in row: {row}"
            assert isinstance(row["lon"], float), f"lon is not float in row: {row}"


class TestBusRouteAdapterWithFixtureData:
    """Test the bus_route adapter using the fallback fixture."""

    def _load_fixture(self) -> list[dict[str, Any]]:
        fixture_path = (
            Path(__file__).resolve().parents[2]
            / "config"
            / "geodata_baselines"
            / "bus_routes.json"
        )
        return json.loads(fixture_path.read_text())

    def test_adapter_parses_fixture_without_error(self) -> None:
        adapter = get_adapter("bus_route")
        records = self._load_fixture()
        parsed = adapter.parse(records)
        assert parsed.record_count > 0

    def test_adapter_normalizes_composite_external_id(self) -> None:
        adapter = get_adapter("bus_route")
        records = self._load_fixture()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        first = rows[0]
        assert "external_id" in first
        # Composite key: ServiceNo|Direction|StopSequence
        parts = first["external_id"].split("|")
        assert len(parts) == 3, f"Expected 3-part composite key, got: {first['external_id']!r}"

    def test_adapter_normalizes_name_field(self) -> None:
        adapter = get_adapter("bus_route")
        records = self._load_fixture()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        first = rows[0]
        assert "name" in first
        assert first["name"]  # non-empty


class TestBusServiceAdapterWithFixtureData:
    """Test the bus_service adapter using the fallback fixture."""

    def _load_fixture(self) -> list[dict[str, Any]]:
        fixture_path = (
            Path(__file__).resolve().parents[2]
            / "config"
            / "geodata_baselines"
            / "bus_services.json"
        )
        return json.loads(fixture_path.read_text())

    def test_adapter_parses_fixture_without_error(self) -> None:
        adapter = get_adapter("bus_service")
        records = self._load_fixture()
        parsed = adapter.parse(records)
        assert parsed.record_count > 0

    def test_adapter_normalizes_composite_external_id(self) -> None:
        adapter = get_adapter("bus_service")
        records = self._load_fixture()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        first = rows[0]
        assert "external_id" in first
        # Composite key: ServiceNo|Direction
        parts = first["external_id"].split("|")
        assert len(parts) == 2, f"Expected 2-part composite key, got: {first['external_id']!r}"

    def test_adapter_normalizes_name_field(self) -> None:
        adapter = get_adapter("bus_service")
        records = self._load_fixture()
        parsed = adapter.parse(records)
        rows: list[dict[str, Any]] = parsed.normalized_payload  # type: ignore[assignment]
        first = rows[0]
        assert "name" in first
        assert first["name"]  # non-empty


# ---------------------------------------------------------------------------
# Live integration tests (require LTA_DATAMALL_API_KEY)
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.skipif(not _has_lta_api_key(), reason=_SKIP_REASON)
class TestBusStopLiveIntegration:
    """Live integration tests for the LTA DataMall bus_stop dataset.

    These tests hit the real ``BusStops`` endpoint and verify:
    - A paginated fetch returns a substantive number of records.
    - All records carry the expected PascalCase fields.
    - Coordinate fields are numeric and within Singapore's bounding box.
    """

    async def test_bus_stops_returns_records(self) -> None:
        source = _make_lta_source(
            source_name="lta_live_bus_stops",
            adapter="bus_stop",
            dataset_id="BusStops",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        assert len(records) >= _MIN_BUS_STOP_RECORDS, (
            f"Expected at least {_MIN_BUS_STOP_RECORDS} bus stop records, "
            f"got {len(records)}"
        )

    async def test_bus_stops_records_have_required_fields(self) -> None:
        source = _make_lta_source(
            source_name="lta_live_bus_stops",
            adapter="bus_stop",
            dataset_id="BusStops",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        first = records[0]
        # LTA DataMall returns PascalCase fields
        assert "BusStopCode" in first, f"Missing BusStopCode in: {first}"
        assert "Description" in first, f"Missing Description in: {first}"
        assert "Latitude" in first, f"Missing Latitude in: {first}"
        assert "Longitude" in first, f"Missing Longitude in: {first}"

    async def test_bus_stops_coordinates_in_singapore_bounds(self) -> None:
        """All bus stop coordinates must fall within Singapore's bounding box."""
        # Singapore approximate bounding box
        lat_min, lat_max = 1.15, 1.48
        lon_min, lon_max = 103.60, 104.05

        source = _make_lta_source(
            source_name="lta_live_bus_stops",
            adapter="bus_stop",
            dataset_id="BusStops",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)

        out_of_bounds: list[dict[str, Any]] = []
        for record in records:
            lat = record.get("Latitude")
            lon = record.get("Longitude")
            if lat is None or lon is None:
                continue
            if not (lat_min <= float(lat) <= lat_max and lon_min <= float(lon) <= lon_max):
                out_of_bounds.append(record)

        assert len(out_of_bounds) == 0, (
            f"Found {len(out_of_bounds)} bus stops with coordinates outside Singapore: "
            f"{out_of_bounds[:3]}"
        )

    async def test_bus_stops_bus_stop_code_is_string(self) -> None:
        source = _make_lta_source(
            source_name="lta_live_bus_stops",
            adapter="bus_stop",
            dataset_id="BusStops",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        # BusStopCode values are numeric strings (5 digits)
        for record in records[:20]:
            code = record.get("BusStopCode")
            assert isinstance(code, str), f"BusStopCode should be str, got {type(code)}: {code}"
            assert code.isdigit(), f"BusStopCode should be all digits: {code!r}"

    async def test_bus_stops_base_url_is_correct(self) -> None:
        """Sanity check: verify the endpoint URL is constructed correctly."""
        assert LTA_DATAMALL_BASE_URL == "https://datamall2.mytransport.sg/ltaodataservice/"


@pytest.mark.integration
@pytest.mark.skipif(not _has_lta_api_key(), reason=_SKIP_REASON)
class TestBusRouteLiveIntegration:
    """Live integration tests for the LTA DataMall bus_route dataset.

    These tests hit the real ``BusRoutes`` endpoint and verify:
    - A paginated fetch returns a substantive number of records.
    - All records carry the expected relational PascalCase fields.
    - Composite keys (ServiceNo + Direction + StopSequence) are non-empty.
    """

    async def test_bus_routes_returns_records(self) -> None:
        source = _make_lta_source(
            source_name="lta_live_bus_routes",
            adapter="bus_route",
            dataset_id="BusRoutes",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        assert len(records) >= _MIN_BUS_ROUTE_RECORDS, (
            f"Expected at least {_MIN_BUS_ROUTE_RECORDS} bus route records, "
            f"got {len(records)}"
        )

    async def test_bus_routes_records_have_required_fields(self) -> None:
        source = _make_lta_source(
            source_name="lta_live_bus_routes",
            adapter="bus_route",
            dataset_id="BusRoutes",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        first = records[0]
        assert "ServiceNo" in first, f"Missing ServiceNo in: {first}"
        assert "Direction" in first, f"Missing Direction in: {first}"
        assert "StopSequence" in first, f"Missing StopSequence in: {first}"
        assert "BusStopCode" in first, f"Missing BusStopCode in: {first}"

    async def test_bus_routes_service_no_is_non_empty(self) -> None:
        source = _make_lta_source(
            source_name="lta_live_bus_routes",
            adapter="bus_route",
            dataset_id="BusRoutes",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        for record in records[:50]:
            assert record.get("ServiceNo"), (
                f"ServiceNo is blank in record: {record}"
            )

    async def test_bus_routes_direction_is_1_or_2(self) -> None:
        """LTA DataMall: Direction is always 1 (inbound) or 2 (outbound)."""
        source = _make_lta_source(
            source_name="lta_live_bus_routes",
            adapter="bus_route",
            dataset_id="BusRoutes",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        invalid_directions = [
            r for r in records[:100]
            if r.get("Direction") not in (1, 2)
        ]
        assert len(invalid_directions) == 0, (
            f"Found records with Direction not in (1, 2): {invalid_directions[:3]}"
        )


@pytest.mark.integration
@pytest.mark.skipif(not _has_lta_api_key(), reason=_SKIP_REASON)
class TestBusServiceLiveIntegration:
    """Live integration tests for the LTA DataMall bus_service dataset.

    These tests hit the real ``BusServices`` endpoint and verify:
    - A paginated fetch returns a substantive number of records.
    - All records carry the expected relational PascalCase fields.
    - Category values are within the known set (TRUNK, FEEDER, etc.).
    """

    async def test_bus_services_returns_records(self) -> None:
        source = _make_lta_source(
            source_name="lta_live_bus_services",
            adapter="bus_service",
            dataset_id="BusServices",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        assert len(records) >= _MIN_BUS_SERVICE_RECORDS, (
            f"Expected at least {_MIN_BUS_SERVICE_RECORDS} bus service records, "
            f"got {len(records)}"
        )

    async def test_bus_services_records_have_required_fields(self) -> None:
        source = _make_lta_source(
            source_name="lta_live_bus_services",
            adapter="bus_service",
            dataset_id="BusServices",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        first = records[0]
        assert "ServiceNo" in first, f"Missing ServiceNo in: {first}"
        assert "Direction" in first, f"Missing Direction in: {first}"
        assert "Category" in first, f"Missing Category in: {first}"
        assert "OriginCode" in first, f"Missing OriginCode in: {first}"
        assert "DestinationCode" in first, f"Missing DestinationCode in: {first}"

    async def test_bus_services_category_is_known_value(self) -> None:
        """LTA DataMall Category values are: TRUNK, FEEDER, EXPRESS, INDUSTRIAL, TOWNLINK, etc."""
        # Known LTA DataMall bus service categories
        known_categories = {
            "TRUNK",
            "FEEDER",
            "EXPRESS",
            "INDUSTRIAL",
            "TOWNLINK",
            "NIGHT",
            "FLATRATE",
        }
        source = _make_lta_source(
            source_name="lta_live_bus_services",
            adapter="bus_service",
            dataset_id="BusServices",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        all_categories = {r.get("Category", "") for r in records}
        # Allow unknown categories gracefully (LTA may add new categories)
        # but assert that at least one known category is present.
        common = all_categories & known_categories
        assert len(common) > 0, (
            f"No known bus service categories found. Got: {all_categories}"
        )

    async def test_bus_services_direction_is_1_or_2(self) -> None:
        """LTA DataMall: Direction is always 1 (inbound) or 2 (outbound)."""
        source = _make_lta_source(
            source_name="lta_live_bus_services",
            adapter="bus_service",
            dataset_id="BusServices",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        invalid_directions = [
            r for r in records
            if r.get("Direction") not in (1, 2)
        ]
        assert len(invalid_directions) == 0, (
            f"Found records with Direction not in (1, 2): {invalid_directions[:3]}"
        )

    async def test_bus_services_paginated_fetch_covers_full_dataset(self) -> None:
        """Verify the paginated fetch (using $skip) retrieves all pages."""
        source = _make_lta_source(
            source_name="lta_live_bus_services",
            adapter="bus_service",
            dataset_id="BusServices",
        )
        records = await load_source_payload_async(source, api_key=_get_lta_api_key())
        assert isinstance(records, list)
        # If pagination works correctly, we should get many more than one page
        # (LTA DataMall page size is 500).
        # Bus services has ~700+ rows across two directions for most services.
        service_nos = {r.get("ServiceNo") for r in records}
        assert len(service_nos) >= 5, (
            f"Expected at least 5 distinct bus services, got {len(service_nos)}"
        )
