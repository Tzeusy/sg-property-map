"""Validation tests for the Singapore MRT/LRT station code lookup and train_stations baseline.

These tests verify:
- The lookup JSON is structurally valid
- All codes are unique (no duplicates)
- Interchange stations produce one record per code in the expanded baseline fixture
- Known key stations and codes are present (Marina Bay, Outram Park, etc.)
- Coverage thresholds for each line
- train_stations.json (one-per-code format) passes the adapter parse pipeline
- The adapter maps stn_code to external_id for fixture records
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import pytest

from main.geodata.adapters import get_adapter

_REPO_ROOT = Path(__file__).resolve().parents[2]
_LOOKUP_PATH = _REPO_ROOT / "config" / "geodata_baselines" / "station_code_lookup.json"
_STATIONS_FIXTURE_PATH = _REPO_ROOT / "config" / "geodata_baselines" / "train_stations.json"

# Minimum code counts per line — conservative lower bounds that allow for
# station additions without requiring test changes on every TEL/DTL extension.
_MIN_CODES_PER_LINE: dict[str, int] = {
    "NS": 25,
    "EW": 30,
    "NE": 14,
    "CC": 25,
    "DT": 30,
    "TE": 25,
    "BP": 12,
    "SE": 5,
    "SW": 7,
    "PE": 6,
    "PW": 6,
}

# Minimum total codes expected across the whole network
_MIN_TOTAL_CODES = 200

# Key interchange stations that must appear — verifies both the lookup and the
# expanded fixture include all expected codes for the most important stations.
_REQUIRED_INTERCHANGE_CODES: dict[str, list[str]] = {
    "Marina Bay": ["NS27", "CE2", "TE20"],
    "Outram Park": ["EW16", "NE3", "TE17"],
    "Dhoby Ghaut": ["NS24", "NE6", "CC1"],
    "Raffles Place": ["NS26", "EW14"],
    "City Hall": ["NS25", "EW13"],
    "Jurong East": ["NS1", "EW24"],
    "Bishan": ["NS17", "CC15"],
    "Serangoon": ["NE12", "CC13"],
    "Buona Vista": ["EW21", "CC22"],
    "HarbourFront": ["NE1", "CC29"],
    "Paya Lebar": ["EW8", "CC9"],
    "Newton": ["NS21", "DT11"],
    "Bugis": ["EW12", "DT14"],
    "Woodlands": ["NS9", "TE2"],
    "Caldecott": ["CC17", "TE9"],
    "Botanic Gardens": ["CC19", "DT9"],
    "Chinatown": ["NE4", "DT19"],
    "Orchard": ["NS22", "TE14"],
    "Stevens": ["DT10", "TE11"],
    "Little India": ["NE7", "DT12"],
    "Promenade": ["CC4", "DT15"],
    "Bayfront": ["CE1", "DT16"],
    "Sengkang": ["NE16", "STC"],
    "Punggol": ["NE17", "PTC"],
    "Choa Chu Kang": ["NS4", "BP1"],
    "Bukit Panjang": ["DT1", "BP6"],
    "Expo": ["CG1", "DT35"],
    "Tampines": ["EW2", "DT32"],
}


@pytest.fixture(scope="module")
def lookup_data() -> dict:
    """Load the station code lookup JSON."""
    assert _LOOKUP_PATH.exists(), f"Station code lookup not found: {_LOOKUP_PATH}"
    return json.loads(_LOOKUP_PATH.read_text())


@pytest.fixture(scope="module")
def stations_fixture() -> list[dict]:
    """Load the train stations fixture JSON (one record per code)."""
    assert _STATIONS_FIXTURE_PATH.exists(), (
        f"Train stations fixture not found: {_STATIONS_FIXTURE_PATH}"
    )
    return json.loads(_STATIONS_FIXTURE_PATH.read_text())


@pytest.fixture(scope="module")
def all_codes(lookup_data: dict) -> list[str]:
    """All station codes extracted from the lookup."""
    codes: list[str] = []
    for station in lookup_data["stations"]:
        codes.extend(station["codes"])
    return codes


class TestLookupStructure:
    """Structural correctness of station_code_lookup.json."""

    def test_lookup_file_has_stations_key(self, lookup_data: dict) -> None:
        assert "stations" in lookup_data

    def test_each_station_has_required_fields(self, lookup_data: dict) -> None:
        for station in lookup_data["stations"]:
            assert "name" in station, f"Missing 'name' in {station}"
            assert "codes" in station, f"Missing 'codes' in {station}"
            assert "lat" in station, f"Missing 'lat' in {station}"
            assert "lon" in station, f"Missing 'lon' in {station}"
            assert "lifecycle_state" in station, f"Missing 'lifecycle_state' in {station}"

    def test_each_station_has_at_least_one_code(self, lookup_data: dict) -> None:
        for station in lookup_data["stations"]:
            assert len(station["codes"]) >= 1, (
                f"Station '{station['name']}' has no codes"
            )

    def test_all_codes_match_lta_pattern(self, all_codes: list[str]) -> None:
        """Every code must match the LTA naming convention (letters + digits, or terminal codes)."""
        valid_pattern = re.compile(r"^[A-Z]{1,3}\d{1,2}$|^(STC|PTC)$")
        invalid = [code for code in all_codes if not valid_pattern.match(code)]
        assert not invalid, f"Codes with unexpected format: {invalid}"

    def test_no_duplicate_codes_in_lookup(self, all_codes: list[str]) -> None:
        counts = Counter(all_codes)
        duplicates = {code: count for code, count in counts.items() if count > 1}
        assert not duplicates, f"Duplicate station codes in lookup: {duplicates}"

    def test_no_duplicate_station_names_in_lookup(self, lookup_data: dict) -> None:
        name_counts = Counter(s["name"] for s in lookup_data["stations"])
        duplicates = {name: count for name, count in name_counts.items() if count > 1}
        assert not duplicates, f"Duplicate station names in lookup: {duplicates}"

    def test_coordinates_are_within_singapore_bounds(self, lookup_data: dict) -> None:
        """All coordinates must be within reasonable Singapore bounding box."""
        # Singapore lat: 1.15 to 1.48, lon: 103.60 to 104.00
        for station in lookup_data["stations"]:
            lat, lon = station["lat"], station["lon"]
            assert 1.15 <= lat <= 1.48, (
                f"Station '{station['name']}' lat {lat} out of Singapore bounds"
            )
            assert 103.60 <= lon <= 104.00, (
                f"Station '{station['name']}' lon {lon} out of Singapore bounds"
            )

    def test_all_lifecycle_states_are_valid(self, lookup_data: dict) -> None:
        valid_states = {"operational", "under_construction", "planned", "closed"}
        for station in lookup_data["stations"]:
            assert station["lifecycle_state"] in valid_states, (
                f"Station '{station['name']}' has invalid lifecycle_state "
                f"'{station['lifecycle_state']}'"
            )


class TestCoverageThresholds:
    """Station count thresholds — validates the lookup is reasonably complete."""

    def test_total_codes_meet_minimum(self, all_codes: list[str]) -> None:
        assert len(all_codes) >= _MIN_TOTAL_CODES, (
            f"Expected at least {_MIN_TOTAL_CODES} station codes, got {len(all_codes)}"
        )

    @pytest.mark.parametrize("line,minimum", list(_MIN_CODES_PER_LINE.items()))
    def test_line_has_minimum_codes(
        self, all_codes: list[str], line: str, minimum: int
    ) -> None:
        # Narrow match: code starts with line prefix and the rest is purely digits
        # e.g. "NS" matches NS1, NS27 but not NE1 or CC1
        matched = [c for c in all_codes if re.match(rf"^{re.escape(line)}\d+$", c)]
        assert len(matched) >= minimum, (
            f"{line} line has {len(matched)} codes, expected >= {minimum}"
        )


class TestInterchangeStations:
    """Interchange stations must have all expected codes in the lookup."""

    @pytest.mark.parametrize(
        "station_name,expected_codes", list(_REQUIRED_INTERCHANGE_CODES.items())
    )
    def test_interchange_station_has_all_codes(
        self,
        lookup_data: dict,
        station_name: str,
        expected_codes: list[str],
    ) -> None:
        station_entries = [s for s in lookup_data["stations"] if s["name"] == station_name]
        assert station_entries, f"Station '{station_name}' not found in lookup"
        # Collect all codes for this station name (should be in one entry)
        found_codes: list[str] = []
        for entry in station_entries:
            found_codes.extend(entry["codes"])
        for expected in expected_codes:
            assert expected in found_codes, (
                f"Station '{station_name}' missing code '{expected}' (found: {found_codes})"
            )


class TestTrainStationsFixture:
    """train_stations.json — one-per-code fallback fixture, parseable by the adapter.

    The fixture is generated from station_code_lookup.json and contains one
    record per station code (e.g. Dhoby Ghaut yields NS24, NE6, CC1 as
    separate records).  Each record carries ``stn_code``, ``station_name``,
    ``lat``, ``lon``, and ``lifecycle_state``.
    """

    def test_fixture_parses_without_errors(self, stations_fixture: list[dict]) -> None:
        adapter = get_adapter("train_station")
        result = adapter.parse(stations_fixture)
        assert result.record_count > 0

    def test_fixture_has_expected_record_count(self, stations_fixture: list[dict]) -> None:
        """The fixture has 215 records — one per station code.

        183 unique stations expand to 215 per-code records because interchange
        stations contribute one record per line code.  For example:
        - Dhoby Ghaut → NS24, NE6, CC1 (3 records)
        - Marina Bay  → NS27, CE2, TE20 (3 records)
        - Jurong East → NS1, EW24 (2 records)
        """
        assert len(stations_fixture) == 215, (
            f"Expected 215 per-code records, got {len(stations_fixture)}"
        )

    def test_each_fixture_record_has_required_fields(self, stations_fixture: list[dict]) -> None:
        required = {"stn_code", "station_name", "lat", "lon", "lifecycle_state"}
        for record in stations_fixture:
            missing = required - set(record.keys())
            assert not missing, f"Record missing fields {missing}: {record}"

    def test_each_fixture_record_has_non_blank_stn_code(
        self, stations_fixture: list[dict]
    ) -> None:
        for record in stations_fixture:
            assert record["stn_code"].strip(), (
                f"Record has blank stn_code: {record}"
            )

    def test_each_fixture_record_has_non_blank_station_name(
        self, stations_fixture: list[dict]
    ) -> None:
        for record in stations_fixture:
            assert record["station_name"].strip(), (
                f"Record has blank station_name: {record}"
            )

    def test_all_coordinates_within_singapore_bounds(
        self, stations_fixture: list[dict]
    ) -> None:
        for record in stations_fixture:
            lat, lon = record["lat"], record["lon"]
            assert 1.15 <= lat <= 1.48, (
                f"Station '{record['station_name']}' ({record['stn_code']}) lat {lat} out of bounds"
            )
            assert 103.60 <= lon <= 104.00, (
                f"Station '{record['station_name']}' ({record['stn_code']}) lon {lon} out of bounds"
            )

    def test_interchange_stations_have_multiple_records(
        self, stations_fixture: list[dict]
    ) -> None:
        """Interchange stations produce one record per line code."""
        # Dhoby Ghaut should appear as NS24, NE6, CC1
        dhoby_codes = {
            r["stn_code"] for r in stations_fixture if r["station_name"] == "Dhoby Ghaut"
        }
        assert dhoby_codes == {"NS24", "NE6", "CC1"}, (
            f"Dhoby Ghaut codes: expected {{NS24, NE6, CC1}}, got {dhoby_codes}"
        )
        # Marina Bay should appear as NS27, CE2, TE20
        marina_codes = {
            r["stn_code"] for r in stations_fixture if r["station_name"] == "Marina Bay"
        }
        assert marina_codes == {"NS27", "CE2", "TE20"}, (
            f"Marina Bay codes: expected {{NS27, CE2, TE20}}, got {marina_codes}"
        )

    def test_key_station_codes_present(self, stations_fixture: list[dict]) -> None:
        """Key station codes expected in the fixture are present."""
        all_codes = {r["stn_code"] for r in stations_fixture}
        expected = ["NS27", "EW14", "NE6", "CC1", "DT17", "TE20", "BP1", "SE3"]
        for code in expected:
            assert code in all_codes, f"Expected station code '{code}' not found in fixture"

    def test_all_stn_codes_unique(self, stations_fixture: list[dict]) -> None:
        """Every stn_code in the fixture is unique (one record per code)."""
        codes = [r["stn_code"] for r in stations_fixture]
        from collections import Counter
        duplicates = {c: n for c, n in Counter(codes).items() if n > 1}
        assert not duplicates, f"Duplicate stn_codes in fixture: {duplicates}"

    def test_adapter_normalized_output_has_stn_code_as_external_id(
        self, stations_fixture: list[dict]
    ) -> None:
        """The adapter maps stn_code → external_id in normalized output."""
        adapter = get_adapter("train_station")
        result = adapter.parse(stations_fixture)
        normalized = result.normalized_payload
        assert isinstance(normalized, list)
        for record in normalized:
            assert "external_id" in record, f"Normalized record missing external_id: {record}"
            assert record["external_id"], f"Normalized record has blank external_id: {record}"
            # external_id should be a station code, not a full station description
            eid = record["external_id"]
            assert not eid.endswith("STATION"), (
                f"external_id looks like stn_nam_de format instead of stn_code: {eid}"
            )
