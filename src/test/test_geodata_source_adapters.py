"""Tests for geodata source adapters."""

from __future__ import annotations

from copy import deepcopy

import pytest

from main.geodata.adapters import SchemaValidationError, get_adapter


@pytest.mark.parametrize(
    ("adapter_name", "payload", "expected_records"),
    [
        (
            "train_station",
            [
                {"stn_code": "NS27", "name": "Marina Bay", "lat": 1.27, "lon": 103.85},
                {"stn_code": "DT17", "name": "Downtown", "lat": 1.28, "lon": 103.85},
            ],
            2,
        ),
        (
            "train_station_exit",
            [
                {
                    "stn_name": "MARINA BAY MRT STATION",
                    "exit_code": "Exit A",
                    "lat": 1.2763,
                    "lon": 103.8548,
                },
                {
                    "stn_name": "MARINA BAY MRT STATION",
                    "exit_code": "Exit B",
                    "lat": 1.2761,
                    "lon": 103.8546,
                },
            ],
            2,
        ),
        (
            "bus_stop",
            [
                {
                    "bus_stop_code": "03509",
                    "description": "Opp AIA Twr",
                    "latitude": 1.27,
                    "longitude": 103.85,
                }
            ],
            1,
        ),
        (
            "hawker_centre",
            [
                {
                    "hawker_id": "HC001",
                    "name": "Maxwell Food Centre",
                    "lat": 1.28,
                    "lon": 103.84,
                    "address": "1 Kadayanallur Street",
                }
            ],
            1,
        ),
        (
            "shopping_mall",
            [
                {
                    "mall_id": "M001",
                    "mall_name": "Marina Square",
                    "lat": 1.29,
                    "lon": 103.85,
                }
            ],
            1,
        ),
        (
            "shopping_mall",
            [
                {
                    "ADDRESSPOSTALCODE": "039594",
                    "NAME": "Marina Square",
                    "Lat": 1.2912,
                    "Lng": 103.8579,
                }
            ],
            1,
        ),
        (
            "supermarket",
            [
                {
                    "store_id": "S001",
                    "store_name": "FairPrice Finest",
                    "lat": 1.28,
                    "lon": 103.85,
                    "operator": "NTUC",
                }
            ],
            1,
        ),
        (
            "school",
            [
                {
                    "school_name": "Sample Primary School",
                    "lat": 1.3001,
                    "lon": 103.8001,
                    "postal_code": "123456",
                }
            ],
            1,
        ),
        (
            "preschool",
            [
                {
                    "preschool_name": "Sample Preschool",
                    "lat": 1.3245,
                    "lon": 103.8569,
                    "centre_code": "PC-001",
                }
            ],
            1,
        ),
        (
            "childcare",
            [
                {
                    "childcare_name": "Sample Childcare Centre",
                    "lat": 1.3372,
                    "lon": 103.7836,
                    "centre_code": "CC-001",
                }
            ],
            1,
        ),
        (
            "hospital",
            [
                {
                    "id": "wiki-sg-hospital:tan-tock-seng-hospital",
                    "name": "Tan Tock Seng Hospital",
                    "lat": 1.3214,
                    "lon": 103.8452,
                }
            ],
            1,
        ),
        (
            "park",
            [
                {
                    "park_id": "PARK-001",
                    "park_name": "Sample Park",
                    "lat": 1.3129,
                    "lon": 103.8262,
                }
            ],
            1,
        ),
        (
            "police_station",
            [
                {
                    "id": "PS-001",
                    "name": "Central Police Station",
                    "lat": 1.2897,
                    "lon": 103.8486,
                }
            ],
            1,
        ),
        (
            "sports_facility",
            [
                {
                    "external_id": "sports-facility:bishan-sports-hall|579827",
                    "name": "Bishan Sports Hall",
                    "lat": 1.3513,
                    "lon": 103.8489,
                    "sports_subtype": "badminton_court",
                }
            ],
            1,
        ),
        (
            "police_station",
            [
                {
                    "external_id": "police-station:central-police-division-hq|059818",
                    "name": "Central Police Division HQ",
                    "lat": 1.2865,
                    "lon": 103.8502,
                }
            ],
            1,
        ),
        (
            "bus_route",
            [
                {
                    "ServiceNo": "65",
                    "Operator": "SBST",
                    "Direction": 1,
                    "StopSequence": 1,
                    "BusStopCode": "64009",
                    "Distance": 0.0,
                    "WD_FirstBus": "0500",
                    "WD_LastBus": "2300",
                    "SAT_FirstBus": "0500",
                    "SAT_LastBus": "2300",
                    "SUN_FirstBus": "0600",
                    "SUN_LastBus": "2300",
                },
                {
                    "ServiceNo": "225G",
                    "Operator": "SBST",
                    "Direction": 1,
                    "StopSequence": 1,
                    "BusStopCode": "44009",
                    "Distance": 0.0,
                    "WD_FirstBus": "0600",
                    "WD_LastBus": "2200",
                    "SAT_FirstBus": "0600",
                    "SAT_LastBus": "2200",
                    "SUN_FirstBus": "0700",
                    "SUN_LastBus": "2200",
                },
            ],
            2,
        ),
        (
            "bus_service",
            [
                {
                    "ServiceNo": "65",
                    "Operator": "SBST",
                    "Direction": 1,
                    "Category": "TRUNK",
                    "OriginCode": "64009",
                    "DestinationCode": "17009",
                    "AM_Peak_Freq": "06-08",
                    "AM_Offpeak_Freq": "09-15",
                    "PM_Peak_Freq": "06-10",
                    "PM_Offpeak_Freq": "09-15",
                    "LoopDesc": "",
                },
                {
                    "ServiceNo": "225G",
                    "Operator": "SBST",
                    "Direction": 1,
                    "Category": "TRUNK",
                    "OriginCode": "44009",
                    "DestinationCode": "44009",
                    "AM_Peak_Freq": "10-15",
                    "AM_Offpeak_Freq": "12-18",
                    "PM_Peak_Freq": "10-15",
                    "PM_Offpeak_Freq": "12-18",
                    "LoopDesc": "Bukit Batok",
                },
            ],
            2,
        ),
        (
            "transit_topology",
            {
                "lines": [{"line_code": "NSL", "line_name": "North South Line"}],
                "stations": [
                    {
                        "station_code": "NS27",
                        "station_name": "Marina Bay",
                        "lat": 1.27,
                        "lon": 103.85,
                    }
                ],
                "segments": [
                    {
                        "line_code": "NSL",
                        "sequence": 1,
                        "path": [[103.85, 1.27], [103.86, 1.26]],
                    }
                ],
                "station_lines": [{"station_code": "NS27", "line_code": "NSL"}],
            },
            4,
        ),
    ],
)
def test_adapter_parses_payloads(
    adapter_name: str,
    payload: dict[str, object] | list[dict[str, object]],
    expected_records: int,
) -> None:
    parsed = get_adapter(adapter_name).parse(payload)

    assert parsed.dataset_key
    assert parsed.record_count == expected_records
    assert parsed.schema_fields
    assert parsed.required_fields


@pytest.mark.parametrize(
    ("adapter_name", "payload"),
    [
        (
            "train_station",
            [{"stn_code": "NS27", "name": "Marina Bay", "lon": 103.85}],
        ),
        (
            # train_station_exit: missing lat entirely
            "train_station_exit",
            [{"stn_name": "MARINA BAY MRT STATION", "exit_code": "Exit A", "lon": 103.85}],
        ),
        (
            "bus_stop",
            [{"bus_stop_code": "03509", "description": "Opp AIA Twr", "longitude": 103.85}],
        ),
        (
            "hawker_centre",
            [{"hawker_id": "HC001", "name": "Maxwell", "lon": 103.84}],
        ),
        (
            "shopping_mall",
            [{"mall_id": "M001", "mall_name": "Marina Square", "lon": 103.85}],
        ),
        (
            "supermarket",
            [{"store_id": "S001", "store_name": "FairPrice", "lon": 103.85}],
        ),
        (
            "school",
            [{"school_name": "Sample Primary School", "lon": 103.8001}],
        ),
        (
            "preschool",
            [{"preschool_name": "Sample Preschool", "lon": 103.8569}],
        ),
        (
            "childcare",
            [{"childcare_name": "Sample Childcare Centre", "lon": 103.7836}],
        ),
        (
            "hospital",
            [{"id": "wiki-sg-hospital:sg-general", "name": "SGH", "lon": 103.8365}],
        ),
        (
            "park",
            [{"park_name": "Sample Park", "lon": 103.8262}],
        ),
        (
            "police_station",
            [{"id": "PS-001", "name": "Central Police Station", "lon": 103.8486}],
        ),
        (
            "sports_facility",
            [
                {
                    "external_id": "sports-facility:test|000000",
                    "name": "Test Facility",
                    "lon": 103.85,
                }
            ],
        ),
        (
            # bus_route: missing Direction column entirely
            "bus_route",
            [{"ServiceNo": "65", "StopSequence": 1, "BusStopCode": "64009"}],
        ),
        (
            # bus_service: missing Direction column entirely
            "bus_service",
            [{"ServiceNo": "65", "Category": "TRUNK", "OriginCode": "64009"}],
        ),
        (
            "transit_topology",
            {
                "lines": [{"line_code": "NSL", "line_name": "North South Line"}],
                "stations": [
                    {
                        "station_name": "Marina Bay",
                        "lat": 1.27,
                        "lon": 103.85,
                    }
                ],
                "segments": [
                    {
                        "line_code": "NSL",
                        "sequence": 1,
                        "path": [[103.85, 1.27], [103.86, 1.26]],
                    }
                ],
                "station_lines": [{"station_code": "NS27", "line_code": "NSL"}],
            },
        ),
    ],
)
def test_adapter_missing_required_fields_raise_schema_validation(
    adapter_name: str,
    payload: dict[str, object] | list[dict[str, object]],
) -> None:
    with pytest.raises(SchemaValidationError):
        get_adapter(adapter_name).parse(deepcopy(payload))


def test_bus_route_adapter_generates_composite_external_id() -> None:
    """bus_route external_id is composed of ServiceNo|Direction|StopSequence."""
    payload = [
        {
            "ServiceNo": "65",
            "Direction": 1,
            "StopSequence": 3,
            "BusStopCode": "64029",
            "Distance": 1.5,
        }
    ]
    parsed = get_adapter("bus_route").parse(payload)
    assert parsed.record_count == 1
    assert isinstance(parsed.normalized_payload, list)
    row = parsed.normalized_payload[0]
    assert row["external_id"] == "65|1|3"
    assert row["name"] == "65"
    assert row["lifecycle_state"] == "operational"
    # Source fields not used as key parts should appear in attributes.
    assert "BusStopCode" in row["attributes"]


def test_bus_service_adapter_generates_composite_external_id() -> None:
    """bus_service external_id is composed of ServiceNo|Direction."""
    payload = [
        {
            "ServiceNo": "65",
            "Direction": 2,
            "Category": "TRUNK",
            "OriginCode": "17009",
            "DestinationCode": "64009",
        }
    ]
    parsed = get_adapter("bus_service").parse(payload)
    assert parsed.record_count == 1
    assert isinstance(parsed.normalized_payload, list)
    row = parsed.normalized_payload[0]
    assert row["external_id"] == "65|2"
    assert row["name"] == "65"
    assert row["lifecycle_state"] == "operational"
    assert "OriginCode" in row["attributes"]


def test_supermarket_adapter_prefers_description_for_external_id() -> None:
    payload = [
        {
            "name": "NTUC FairPrice",
            "description": "BLK 1 TANJONG PAGAR PLAZA #01-01",
            "lat": 1.2768,
            "lon": 103.8432,
        }
    ]
    parsed = get_adapter("supermarket").parse(payload)
    assert parsed.record_count == 1
    assert isinstance(parsed.normalized_payload, list)
    row = parsed.normalized_payload[0]
    assert row["external_id"] == "BLK 1 TANJONG PAGAR PLAZA #01-01"
    assert row["name"] == "NTUC FairPrice"


def test_sports_facility_adapter_preserves_sports_subtype_attribute() -> None:
    payload = [
        {
            "external_id": "sports-facility:jurong-east-swimming-complex|609731",
            "name": "Jurong East Swimming Complex",
            "lat": 1.3453,
            "lon": 103.7292,
            "sports_subtype": "swimming_pool",
        }
    ]
    parsed = get_adapter("sports_facility").parse(payload)
    assert parsed.record_count == 1
    assert isinstance(parsed.normalized_payload, list)
    row = parsed.normalized_payload[0]
    assert row["external_id"] == "sports-facility:jurong-east-swimming-complex|609731"
    assert row["name"] == "Jurong East Swimming Complex"
    assert row["attributes"]["sports_subtype"] == "swimming_pool"


def test_sports_facility_adapter_handles_csv_normalized_rows() -> None:
    """Rows from CSV-parsed data.gov.sg (lowercased keys, name injected by normalizer)."""
    payload = [
        {
            "venuename": "BISHAN SPORTS HALL",
            "postalcode": "579827",
            "latitude": "1.3513",
            "longitude": "103.8489",
            "sportsfacility": "Badminton Hall",
            "sports_subtype": "badminton_court",
            "name": "BISHAN SPORTS HALL",
            "external_id": "sports-facility:bishan-sports-hall|579827|badminton_court",
        }
    ]
    parsed = get_adapter("sports_facility").parse(payload)
    assert parsed.record_count == 1
    assert isinstance(parsed.normalized_payload, list)
    row = parsed.normalized_payload[0]
    assert row["name"] == "BISHAN SPORTS HALL"
    assert row["external_id"] == "sports-facility:bishan-sports-hall|579827|badminton_court"
    assert row["lat"] == pytest.approx(1.3513)
    assert row["lon"] == pytest.approx(103.8489)


def test_police_station_adapter_rejects_non_numeric_coordinates() -> None:
    payload = [
        {
            "external_id": "police-station:central-police-division-hq|059818",
            "name": "Central Police Division HQ",
            "lat": "not-a-float",
            "lon": 103.8502,
        }
    ]
    with pytest.raises(SchemaValidationError):
        get_adapter("police_station").parse(payload)


@pytest.mark.parametrize(
    ("service_no", "direction", "stop_seq", "expected_id"),
    [
        ("225G", 1, 1, "225G|1|1"),
        ("225W", 1, 1, "225W|1|1"),
        ("243G", 1, 2, "243G|1|2"),
        ("410W", 1, 1, "410W|1|1"),
    ],
)
def test_bus_route_adapter_handles_loop_service_suffixes(
    service_no: str,
    direction: int,
    stop_seq: int,
    expected_id: str,
) -> None:
    """Loop services with G/W suffixes produce distinct composite identity keys."""
    payload = [
        {
            "ServiceNo": service_no,
            "Direction": direction,
            "StopSequence": stop_seq,
            "BusStopCode": "99001",
            "Distance": 0.0,
        }
    ]
    parsed = get_adapter("bus_route").parse(payload)
    assert isinstance(parsed.normalized_payload, list)
    assert parsed.normalized_payload[0]["external_id"] == expected_id


def test_bus_route_adapter_raises_on_blank_required_row_field() -> None:
    """A row with a blank StopSequence value should raise SchemaValidationError."""
    payload = [
        {
            "ServiceNo": "65",
            "Direction": 1,
            "StopSequence": "",
            "BusStopCode": "64009",
        }
    ]
    with pytest.raises(SchemaValidationError):
        get_adapter("bus_route").parse(payload)


def test_bus_service_adapter_raises_on_blank_required_row_field() -> None:
    """A row with a blank Direction value should raise SchemaValidationError."""
    payload = [
        {
            "ServiceNo": "65",
            "Direction": None,
            "Category": "TRUNK",
        }
    ]
    with pytest.raises(SchemaValidationError):
        get_adapter("bus_service").parse(payload)


def test_bus_route_adapter_does_not_require_lat_lon() -> None:
    """bus_route adapter must succeed even when lat/lon are absent from the payload."""
    payload = [
        {
            "ServiceNo": "65",
            "Direction": 1,
            "StopSequence": 1,
            "BusStopCode": "64009",
        }
    ]
    # Should not raise — lat/lon are not required for relational datasets.
    parsed = get_adapter("bus_route").parse(payload)
    assert parsed.record_count == 1


def test_bus_service_adapter_does_not_require_lat_lon() -> None:
    """bus_service adapter must succeed even when lat/lon are absent from the payload."""
    payload = [
        {
            "ServiceNo": "65",
            "Direction": 1,
            "OriginCode": "64009",
            "DestinationCode": "17009",
        }
    ]
    parsed = get_adapter("bus_service").parse(payload)
    assert parsed.record_count == 1


def test_bus_stop_adapter_accepts_lta_datamall_pascalcase_fields() -> None:
    """bus_stop adapter must handle PascalCase fields from LTA DataMall BusStops endpoint.

    The LTA DataMall API returns BusStopCode, Description, Latitude, Longitude
    (all PascalCase).  The adapter must map these to the canonical external_id,
    name, lat, lon fields.
    """
    payload = [
        {
            "BusStopCode": "03509",
            "RoadName": "Raffles Ave",
            "Description": "Opp AIA Twr",
            "Latitude": 1.2771,
            "Longitude": 103.8506,
        }
    ]
    parsed = get_adapter("bus_stop").parse(payload)
    assert parsed.record_count == 1
    assert isinstance(parsed.normalized_payload, list)
    row = parsed.normalized_payload[0]
    assert row["external_id"] == "03509"
    assert row["name"] == "Opp AIA Twr"
    assert row["lat"] == pytest.approx(1.2771)
    assert row["lon"] == pytest.approx(103.8506)
    assert row["lifecycle_state"] == "operational"
    # Non-identity fields should appear in attributes.
    assert "RoadName" in row["attributes"]


def test_bus_stop_adapter_accepts_lowercase_fixture_fields() -> None:
    """bus_stop adapter must continue to handle lowercase fixture fields.

    The fixture files use bus_stop_code, description, latitude, longitude.
    Both fixture and live-API forms must work with the same adapter.
    """
    payload = [
        {
            "bus_stop_code": "03509",
            "description": "Opp AIA Twr",
            "latitude": 1.2771,
            "longitude": 103.8506,
            "lifecycle_state": "operational",
        }
    ]
    parsed = get_adapter("bus_stop").parse(payload)
    assert parsed.record_count == 1
    assert isinstance(parsed.normalized_payload, list)
    row = parsed.normalized_payload[0]
    assert row["external_id"] == "03509"
    assert row["name"] == "Opp AIA Twr"
    assert row["lat"] == pytest.approx(1.2771)
    assert row["lon"] == pytest.approx(103.8506)


def test_bus_stop_adapter_prefers_pascalcase_over_lowercase_when_both_present() -> None:
    """When both PascalCase and lowercase keys are present, PascalCase wins (first alias)."""
    payload = [
        {
            "BusStopCode": "99001",
            "bus_stop_code": "00000",
            "Description": "Primary Name",
            "description": "Secondary Name",
            "Latitude": 1.3,
            "latitude": 1.0,
            "Longitude": 103.9,
            "longitude": 103.0,
        }
    ]
    parsed = get_adapter("bus_stop").parse(payload)
    assert isinstance(parsed.normalized_payload, list)
    row = parsed.normalized_payload[0]
    assert row["external_id"] == "99001"
    assert row["name"] == "Primary Name"
    assert row["lat"] == pytest.approx(1.3)
    assert row["lon"] == pytest.approx(103.9)


def test_train_station_exit_adapter_generates_composite_external_id() -> None:
    """train_station_exit external_id is composed of stn_name|exit_code."""
    payload = [
        {
            "stn_name": "RAFFLES PLACE MRT STATION",
            "exit_code": "Exit A",
            "lat": 1.2840,
            "lon": 103.8513,
        }
    ]
    parsed = get_adapter("train_station_exit").parse(payload)
    assert parsed.record_count == 1
    assert isinstance(parsed.normalized_payload, list)
    row = parsed.normalized_payload[0]
    assert row["external_id"] == "RAFFLES PLACE MRT STATION|Exit A"
    assert row["name"] == "Exit A"
    assert row["lifecycle_state"] == "operational"
    # stn_name must be preserved in attributes for parent-station linkage
    assert row["attributes"]["stn_name"] == "RAFFLES PLACE MRT STATION"


def test_train_station_exit_adapter_preserves_lat_lon() -> None:
    """train_station_exit adapter round-trips lat/lon as floats."""
    payload = [
        {
            "stn_name": "MARINA BAY MRT STATION",
            "exit_code": "Exit B",
            "lat": 1.2763,
            "lon": 103.8548,
        }
    ]
    parsed = get_adapter("train_station_exit").parse(payload)
    assert isinstance(parsed.normalized_payload, list)
    row = parsed.normalized_payload[0]
    assert abs(row["lat"] - 1.2763) < 1e-6
    assert abs(row["lon"] - 103.8548) < 1e-6


def test_train_station_exit_adapter_raises_on_missing_stn_name() -> None:
    """train_station_exit adapter raises SchemaValidationError when stn_name is absent."""
    payload = [
        {
            "exit_code": "Exit A",
            "lat": 1.2840,
            "lon": 103.8513,
        }
    ]
    with pytest.raises(SchemaValidationError):
        get_adapter("train_station_exit").parse(payload)


def test_train_station_exit_adapter_raises_on_missing_exit_code() -> None:
    """train_station_exit adapter raises SchemaValidationError when exit_code is absent."""
    payload = [
        {
            "stn_name": "RAFFLES PLACE MRT STATION",
            "lat": 1.2840,
            "lon": 103.8513,
        }
    ]
    with pytest.raises(SchemaValidationError):
        get_adapter("train_station_exit").parse(payload)


def test_train_station_exit_adapter_requires_lat_lon() -> None:
    """train_station_exit adapter raises SchemaValidationError when lat/lon are absent."""
    payload = [
        {
            "stn_name": "RAFFLES PLACE MRT STATION",
            "exit_code": "Exit A",
        }
    ]
    with pytest.raises(SchemaValidationError):
        get_adapter("train_station_exit").parse(payload)
