"""Tests validating HTTP source snapshot fixture content.

Verifies that each captured snapshot file for HTTP-accessible sources
(URA, OneMap, data.gov.sg, Nominatim) contains the expected
data shape that exercises the parsing logic.

These tests serve as living documentation of the fixture format and a
regression guard: if snapshot content changes (e.g. after re-capture),
these tests will flag unexpected structural changes.
"""

from __future__ import annotations

import pytest

from test.fixtures.snapshots import SnapshotLoader

_loader = SnapshotLoader()


# ---------------------------------------------------------------------------
# URA snapshot
# ---------------------------------------------------------------------------


class TestUraSnapshot:
    """Validate ura/transactions.json structure."""

    @pytest.fixture(autouse=True)
    def _load(self) -> None:
        self.data = _loader.load_json("ura", "transactions.json")

    def test_top_level_is_dict(self) -> None:
        assert isinstance(self.data, dict)

    def test_has_result_array(self) -> None:
        assert "Result" in self.data
        assert isinstance(self.data["Result"], list)
        assert len(self.data["Result"]) >= 1, "Result array must not be empty"

    def test_result_records_have_project_and_street(self) -> None:
        for record in self.data["Result"]:
            assert "project" in record, f"Missing 'project' in {record}"
            assert "street" in record, f"Missing 'street' in {record}"

    def test_rental_records_have_required_fields(self) -> None:
        """Records in the 'rental' sub-array must have area, leaseDate, rent."""
        required = {"areaSqm", "leaseDate", "rent"}
        for group in self.data["Result"]:
            rental_list = group.get("rental", [])
            for txn in rental_list:
                missing = required - txn.keys()
                assert not missing, (
                    f"rental record missing fields {missing} in group {group.get('project')}"
                )

    def test_has_status_success(self) -> None:
        assert self.data.get("Status") == "Success"

    def test_metadata_valid(self) -> None:
        meta = _loader.metadata("ura")
        assert "captured_at" in meta
        assert meta.get("http_status") == 200
        assert "PMI_Resi_Rental" in meta.get("url", "")


# ---------------------------------------------------------------------------
# OneMap snapshot
# ---------------------------------------------------------------------------


class TestOneMapSnapshot:
    """Validate onemap/search_response.json structure."""

    @pytest.fixture(autouse=True)
    def _load(self) -> None:
        self.data = _loader.load_json("onemap", "search_response.json")

    def test_top_level_is_dict(self) -> None:
        assert isinstance(self.data, dict)

    def test_has_results_array(self) -> None:
        assert "results" in self.data
        assert isinstance(self.data["results"], list)
        assert len(self.data["results"]) >= 1

    def test_results_have_latitude_longitude(self) -> None:
        for result in self.data["results"]:
            assert "LATITUDE" in result, f"Missing LATITUDE: {result}"
            assert "LONGITUDE" in result, f"Missing LONGITUDE: {result}"

    def test_latitude_longitude_are_parseable_floats(self) -> None:
        for result in self.data["results"]:
            lat = float(result["LATITUDE"])
            lon = float(result["LONGITUDE"])
            # Singapore bounding box
            assert 1.1 <= lat <= 1.5, f"Latitude {lat} out of Singapore range"
            assert 103.6 <= lon <= 104.1, f"Longitude {lon} out of Singapore range"

    def test_metadata_valid(self) -> None:
        meta = _loader.metadata("onemap")
        assert "captured_at" in meta
        assert meta.get("http_status") == 200
        assert "onemap.gov.sg" in meta.get("url", "")


# ---------------------------------------------------------------------------
# data.gov.sg snapshot
# ---------------------------------------------------------------------------


class TestDataGovSgSnapshot:
    """Validate data_gov_sg/hawker_centres.json structure."""

    @pytest.fixture(autouse=True)
    def _load(self) -> None:
        self.data = _loader.load_json("data_gov_sg", "hawker_centres.json")

    def test_top_level_is_geojson_feature_collection(self) -> None:
        assert isinstance(self.data, dict)
        assert self.data.get("type") == "FeatureCollection"

    def test_has_features_array(self) -> None:
        features = self.data.get("features", [])
        assert isinstance(features, list)
        assert len(features) >= 1, "features array must not be empty"

    def test_features_have_point_geometry_with_coordinates(self) -> None:
        for feature in self.data["features"]:
            geom = feature.get("geometry", {})
            coords = geom.get("coordinates")
            assert coords is not None, f"Feature missing coordinates: {feature}"
            assert len(coords) == 2, f"Expected [lon, lat] pair, got: {coords}"

    def test_coordinates_are_in_singapore_range(self) -> None:
        for feature in self.data["features"]:
            geom = feature.get("geometry", {})
            if geom.get("type") != "Point":
                continue
            lon, lat = geom["coordinates"]
            assert 103.6 <= lon <= 104.1, f"Longitude {lon} out of Singapore range"
            assert 1.1 <= lat <= 1.5, f"Latitude {lat} out of Singapore range"

    def test_metadata_valid(self) -> None:
        meta = _loader.metadata("data_gov_sg")
        assert "captured_at" in meta
        assert meta.get("http_status") in (200, 201)
        assert "data.gov.sg" in meta.get("url", "")


# ---------------------------------------------------------------------------
# Nominatim snapshot
# ---------------------------------------------------------------------------


class TestNominatimSnapshot:
    """Validate nominatim/search_response.json structure."""

    @pytest.fixture(autouse=True)
    def _load(self) -> None:
        self.data = _loader.load_json("nominatim", "search_response.json")

    def test_top_level_is_list(self) -> None:
        assert isinstance(self.data, list)
        assert len(self.data) >= 1

    def test_results_have_lat_lon(self) -> None:
        for result in self.data:
            assert "lat" in result, f"Missing 'lat': {result}"
            assert "lon" in result, f"Missing 'lon': {result}"

    def test_lat_lon_are_parseable_strings_in_singapore_range(self) -> None:
        for result in self.data:
            lat = float(result["lat"])
            lon = float(result["lon"])
            # Singapore bounding box
            assert 1.1 <= lat <= 1.5, f"Latitude {lat} out of Singapore range"
            assert 103.6 <= lon <= 104.1, f"Longitude {lon} out of Singapore range"

    def test_metadata_valid(self) -> None:
        meta = _loader.metadata("nominatim")
        assert "captured_at" in meta
        assert meta.get("http_status") == 200
        assert "nominatim.openstreetmap.org" in meta.get("url", "")
