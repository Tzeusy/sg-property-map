"""Tests for geodata source_config — focusing on the lta_datamall_api fetcher."""

from __future__ import annotations

import json
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import yaml
from sqlalchemy.ext.asyncio import AsyncSession

import main.geodata.source_config as source_config_module
from main.geodata.source_config import (
    LTA_DATAMALL_BASE_URL,
    ONEMAP_THEMES_BASE_URL,
    GeoSourceDefinition,
    load_geodata_source_policies,
    load_source_payload_async,
)

# SyncHandler is Callable[[httpx.Request], httpx.Response]
_SyncHandler = Callable[[httpx.Request], httpx.Response]
_UNUSED_ASYNC_SESSION = cast(AsyncSession, object())

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _disable_lta_datamall_sleep(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep tests fast unless a test explicitly enables pacing delays."""
    monkeypatch.setattr(source_config_module, "_LTA_DATAMALL_MIN_REQUEST_INTERVAL_SECONDS", 0.0)


def _make_lta_source(
    *,
    source_name: str = "lta_test",
    adapter: str = "bus_stop",
    dataset_id: str | None = "BusStops",
) -> GeoSourceDefinition:
    return GeoSourceDefinition(
        source_name=source_name,
        adapter=adapter,
        extraction_method="lta_datamall_api",
        dataset_id=dataset_id,
    )


def _make_onemap_source(
    *,
    source_name: str = "onemap_theme_test",
    adapter: str = "shopping_mall",
    dataset_id: str | None = "shopping_malls",
) -> GeoSourceDefinition:
    return GeoSourceDefinition(
        source_name=source_name,
        adapter=adapter,
        extraction_method="onemap_themes_api",
        dataset_id=dataset_id,
    )


def _make_wikipedia_source(
    *,
    source_name: str = "wikipedia_shopping_malls",
    adapter: str = "shopping_mall",
    dataset_id: str | None = "https://en.wikipedia.org/wiki/List_of_shopping_malls_in_Singapore",
) -> GeoSourceDefinition:
    return GeoSourceDefinition(
        source_name=source_name,
        adapter=adapter,
        extraction_method="wikipedia_shopping_malls",
        dataset_id=dataset_id,
    )


def _make_wikipedia_hospital_source(
    *,
    source_name: str = "wikipedia_hospitals",
    adapter: str = "hospital",
    dataset_id: str | None = "https://en.wikipedia.org/wiki/List_of_hospitals_in_Singapore",
) -> GeoSourceDefinition:
    return GeoSourceDefinition(
        source_name=source_name,
        adapter=adapter,
        extraction_method="wikipedia_hospitals",
        dataset_id=dataset_id,
    )


def _make_data_gov_source(
    *,
    source_name: str = "data_gov_police_station_test",
    adapter: str = "police_station",
    dataset_id: str | None = "d_83525629a0051cffb0d3979b1cbfea96",
) -> GeoSourceDefinition:
    return GeoSourceDefinition(
        source_name=source_name,
        adapter=adapter,
        extraction_method="data_gov_sg_api",
        dataset_id=dataset_id,
    )


def _make_handler(pages: list[list[dict[str, Any]]]) -> _SyncHandler:
    """Build an httpx transport handler that returns successive pages."""
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        page_index = call_count
        call_count += 1
        if page_index < len(pages):
            body = json.dumps({"odata.metadata": "...", "value": pages[page_index]})
        else:
            body = json.dumps({"odata.metadata": "...", "value": []})
        return httpx.Response(200, content=body.encode(), request=request)

    return handler


def _make_error_handler(status_code: int) -> _SyncHandler:
    """Build a transport handler that always returns an HTTP error."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, content=b"error", request=request)

    return handler


@contextmanager
def _patch_client(handler: _SyncHandler) -> Any:
    """Context manager: replace httpx.AsyncClient with a mock-transport-backed client."""

    class _FakeAsyncClient:
        def __init__(self, **_kwargs: object) -> None:
            pass

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        async def get(
            self,
            url: str,
            *,
            headers: dict[str, str] | None = None,
            params: dict[str, str | int] | None = None,
            **_kwargs: object,
        ) -> httpx.Response:
            req_headers: dict[str, str] = headers or {}
            request = httpx.Request("GET", url, headers=req_headers, params=params)
            response = httpx.MockTransport(handler).handle_request(request)
            return response

    with patch("main.geodata.source_config.httpx.AsyncClient", _FakeAsyncClient):
        yield


def _load_raw_geodata_source(dataset_key: str) -> dict[str, Any]:
    config_path = Path(__file__).resolve().parents[2] / "config" / "geodata_sources.yaml"
    raw = yaml.safe_load(config_path.read_text()) or {}
    datasets = raw.get("datasets")
    assert isinstance(datasets, dict)
    source = datasets.get(dataset_key)
    assert isinstance(source, dict), f"Missing dataset '{dataset_key}' in geodata_sources.yaml"
    return source


# ---------------------------------------------------------------------------
# Constant sanity check
# ---------------------------------------------------------------------------


def test_lta_datamall_base_url_is_correct() -> None:
    assert LTA_DATAMALL_BASE_URL == "https://datamall2.mytransport.sg/ltaodataservice/"


@pytest.mark.parametrize("dataset_key", ["park", "supermarket"])
def test_openstreetmap_places_never_fall_back_to_sample_rows_unmarked(dataset_key: str) -> None:
    policy = load_geodata_source_policies()[dataset_key]

    assert policy.primary.source_name == f"openstreetmap_{dataset_key}s"
    assert policy.primary.extraction_method == "basemap_places"
    assert policy.primary.path is not None
    assert not policy.primary.sample
    (fixture,) = policy.fallbacks
    assert fixture.extraction_method == "fixture_json"
    assert fixture.sample


def test_sports_facility_policy_uses_data_gov_primary_with_fixture_fallback() -> None:
    policies = load_geodata_source_policies()
    sports_policy = policies["sports_facility"]

    assert sports_policy.primary.source_name == "data_gov_sg_sports_facilities"
    assert sports_policy.primary.extraction_method == "data_gov_sg_api"
    assert sports_policy.primary.dataset_id == "d_2cfb0867cdeb2b7303068995699dc33b"
    assert sports_policy.primary.path is None

    assert len(sports_policy.fallbacks) == 1
    fallback = sports_policy.fallbacks[0]
    assert fallback.source_name == "data_gov_sg_sports_facilities_fixture"
    assert fallback.extraction_method == "fixture_json"
    assert fallback.path is not None
    assert fallback.path.name == "sports_facilities.json"


def test_load_geodata_source_policies_includes_community_facility_keys() -> None:
    policies = load_geodata_source_policies()
    assert "school" in policies
    assert "preschool" in policies
    assert "childcare" in policies
    assert "hospital" in policies
    assert "park" in policies
    assert "police_station" in policies


def test_school_policy_uses_data_gov_primary_with_fixture_fallback() -> None:
    school_policy = _load_raw_geodata_source("school")
    primary = school_policy["primary"]

    assert primary["source_name"] == "data_gov_sg_moe_schools"
    assert primary["extraction_method"] == "data_gov_sg_api"
    assert primary["dataset_id"] == "d_688b934f82c1059ed0a6993d2a829089"

    fallbacks = school_policy["fallbacks"]
    assert isinstance(fallbacks, list)
    assert len(fallbacks) == 1
    fallback = fallbacks[0]
    assert fallback["source_name"] == "data_gov_sg_moe_schools_fixture"
    assert fallback["extraction_method"] == "fixture_json"
    assert fallback["path"] == "config/geodata_baselines/schools.json"


def test_hospital_policy_uses_wikipedia_primary_with_fixture_fallback() -> None:
    hospital_policy = _load_raw_geodata_source("hospital")
    primary = hospital_policy["primary"]

    assert primary["source_name"] == "wikipedia_hospitals"
    assert primary["extraction_method"] == "wikipedia_hospitals"
    assert primary["dataset_id"] == "https://en.wikipedia.org/wiki/List_of_hospitals_in_Singapore"

    fallbacks = hospital_policy["fallbacks"]
    assert isinstance(fallbacks, list)
    assert len(fallbacks) == 1
    fallback = fallbacks[0]
    assert fallback["source_name"] == "wikipedia_hospitals_fixture"
    assert fallback["extraction_method"] == "fixture_json"
    assert fallback["path"] == "config/geodata_baselines/hospitals.json"


def test_preschool_policy_uses_data_gov_primary_with_fixture_fallback() -> None:
    preschool_policy = _load_raw_geodata_source("preschool")
    primary = preschool_policy["primary"]

    assert primary["source_name"] == "data_gov_sg_preschools"
    assert primary["extraction_method"] == "data_gov_sg_api"
    assert primary["dataset_id"] == "d_61eefab99958fd70e6aab17320a71f1c"

    fallbacks = preschool_policy["fallbacks"]
    assert isinstance(fallbacks, list)
    assert len(fallbacks) == 1
    fallback = fallbacks[0]
    assert fallback["source_name"] == "data_gov_sg_preschools_fixture"
    assert fallback["extraction_method"] == "fixture_json"
    assert fallback["path"] == "config/geodata_baselines/preschools.json"


def test_childcare_policy_uses_data_gov_primary_with_fixture_fallback() -> None:
    childcare_policy = _load_raw_geodata_source("childcare")
    primary = childcare_policy["primary"]

    assert primary["source_name"] == "data_gov_sg_childcare_centres"
    assert primary["extraction_method"] == "data_gov_sg_api"
    assert primary["dataset_id"] == "d_5d668e3f544335f8028f546827b773b4"

    fallbacks = childcare_policy["fallbacks"]
    assert isinstance(fallbacks, list)
    assert len(fallbacks) == 1
    fallback = fallbacks[0]
    assert fallback["source_name"] == "data_gov_sg_childcare_centres_fixture"
    assert fallback["extraction_method"] == "fixture_json"
    assert fallback["path"] == "config/geodata_baselines/childcare_centres.json"


def test_police_station_policy_uses_data_gov_primary_with_fixture_fallback() -> None:
    police_policy = _load_raw_geodata_source("police_station")
    primary = police_policy["primary"]

    assert primary["source_name"] == "data_gov_sg_police_stations"
    assert primary["extraction_method"] == "data_gov_sg_api"
    assert primary["dataset_id"] == "d_83525629a0051cffb0d3979b1cbfea96"

    fallbacks = police_policy["fallbacks"]
    assert isinstance(fallbacks, list)
    assert len(fallbacks) == 1
    fallback = fallbacks[0]
    assert fallback["source_name"] == "data_gov_sg_police_stations_fixture"
    assert fallback["extraction_method"] == "fixture_json"
    assert fallback["path"] == "config/geodata_baselines/police_stations.json"


def test_parse_data_gov_supermarket_extracts_title_case_store_name_from_description() -> None:
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "Name": "kml_1",
                    "Description": (
                        "<center><table><tr><th>LIC_NAME</th>"
                        "<td>SHENG SIONG SUPERMARKET PTE LTD</td></tr>"
                        "<tr><th>BLK_HOUSE</th><td>11</td></tr>"
                        "<tr><th>STR_NAME</th><td>UPPER BOON KENG ROAD</td></tr>"
                        "</table></center>"
                    ),
                },
                "geometry": {"type": "Point", "coordinates": [103.8709, 1.3142, 0.0]},
            }
        ],
    }

    rows = source_config_module._parse_data_gov_response(
        json.dumps(payload),
        dataset_id="d_cac2c32f01960a3ad7202a99c27268a0",
    )

    assert rows[0]["name"] == "Sheng Siong Supermarket Pte Ltd"
    assert rows[0]["store_name"] == "Sheng Siong Supermarket Pte Ltd"
    assert rows[0]["lic_name"] == "SHENG SIONG SUPERMARKET PTE LTD"
    assert rows[0]["blk_house"] == "11"
    assert rows[0]["str_name"] == "UPPER BOON KENG ROAD"


def test_parse_data_gov_preschool_extracts_centre_name_from_kml_description() -> None:
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "Name": "kml_1",
                    "Description": (
                        "<center><table><tr><th>CENTRE_NAME</th>"
                        "<td>LITTLE SEEDS PRESCHOOL</td></tr>"
                        "<tr><th>CENTRE_CODE</th><td>PR1234</td></tr>"
                        "<tr><th>INC_CRC</th><td>ABC123</td></tr>"
                        "<tr><th>FMEL_UPD_D</th><td>2025-01-15</td></tr>"
                        "</table></center>"
                    ),
                },
                "geometry": {"type": "Point", "coordinates": [103.8521, 1.2966, 0.0]},
            }
        ],
    }

    rows = source_config_module._parse_data_gov_response(
        json.dumps(payload),
        dataset_id="d_61eefab99958fd70e6aab17320a71f1c",
    )

    assert rows[0]["name"] == "Little Seeds Preschool"
    assert rows[0]["centre_name"] == "Little Seeds Preschool"
    assert rows[0]["centre_code"] == "PR1234"
    assert rows[0]["lat"] == 1.2966
    assert rows[0]["lon"] == 103.8521


def test_parse_data_gov_preschool_preserves_real_name_over_kml_placeholder() -> None:
    """If Name is not a kml_N placeholder, it should be preserved."""
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "Name": "Already Named Preschool",
                    "Description": (
                        "<center><table><tr><th>CENTRE_NAME</th>"
                        "<td>DIFFERENT NAME</td></tr>"
                        "</table></center>"
                    ),
                },
                "geometry": {"type": "Point", "coordinates": [103.85, 1.30, 0.0]},
            }
        ],
    }

    rows = source_config_module._parse_data_gov_response(
        json.dumps(payload),
        dataset_id="d_61eefab99958fd70e6aab17320a71f1c",
    )

    # Real name should not be overwritten when it is not a kml_N placeholder.
    assert rows[0]["name"] == "Already Named Preschool"
    # centre_name still gets the title-cased extracted value.
    assert rows[0]["centre_name"] == "Different Name"


def test_parse_data_gov_childcare_extracts_centre_name_from_kml_description() -> None:
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "Name": "kml_3",
                    "Description": (
                        "<center><table><tr><th>CENTRE_NAME</th>"
                        "<td>HAPPY TOTS CHILDCARE</td></tr>"
                        "<tr><th>CENTRE_CODE</th><td>CC5678</td></tr>"
                        "</table></center>"
                    ),
                },
                "geometry": {"type": "Point", "coordinates": [103.79, 1.35, 0.0]},
            }
        ],
    }

    rows = source_config_module._parse_data_gov_response(
        json.dumps(payload),
        dataset_id="d_5d668e3f544335f8028f546827b773b4",
    )

    assert rows[0]["name"] == "Happy Tots Childcare"
    assert rows[0]["centre_name"] == "Happy Tots Childcare"
    assert rows[0]["centre_code"] == "CC5678"


def test_parse_data_gov_sports_facility_normalizes_subtype_and_external_id() -> None:
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "VenueName": "Bishan Sports Hall",
                    "SportsFacility": "Badminton Hall",
                    "PostalCode": "579827",
                },
                "geometry": {"type": "Point", "coordinates": [103.8489, 1.3513, 0.0]},
            },
            {
                "type": "Feature",
                "properties": {
                    "VenueName": "Mystery Venue",
                    "SportsFacility": "Rock Climbing Wall",
                    "PostalCode": "123456",
                },
                "geometry": {"type": "Point", "coordinates": [103.85, 1.35, 0.0]},
            },
        ],
    }

    rows = source_config_module._parse_data_gov_response(
        json.dumps(payload),
        dataset_id="d_2cfb0867cdeb2b7303068995699dc33b",
    )

    assert rows[0]["name"] == "Bishan Sports Hall"
    assert rows[0]["sports_subtype"] == "badminton_court"
    assert rows[0]["external_id"] == "sports-facility:bishan-sports-hall|579827|badminton_court"
    assert rows[1]["sports_subtype"] == "climbing_wall"


def test_parse_data_gov_sports_facility_csv_normalizes_name_and_external_id() -> None:
    """CSV path must lowercase headers and resolve VenueName correctly."""
    csv_content = (
        "VenueName,PostalCode,Latitude,Longitude,SportsFacility\n"
        "BISHAN SPORTS HALL,579827,1.3513,103.8489,Badminton Hall\n"
        "BEDOK SWIMMING COMPLEX,469038,1.3254,103.9273,Swimming Pool\n"
    )
    rows = source_config_module._parse_data_gov_response(
        csv_content,
        dataset_id="d_2cfb0867cdeb2b7303068995699dc33b",
    )

    assert len(rows) == 2
    assert rows[0]["name"] == "BISHAN SPORTS HALL"
    assert rows[0]["sports_subtype"] == "badminton_court"
    assert rows[0]["external_id"] == "sports-facility:bishan-sports-hall|579827|badminton_court"
    assert rows[0]["latitude"] == "1.3513"
    assert rows[0]["longitude"] == "103.8489"
    assert rows[1]["name"] == "BEDOK SWIMMING COMPLEX"
    assert rows[1]["sports_subtype"] == "swimming_pool"


def test_parse_data_gov_police_station_normalizes_name_and_external_id() -> None:
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "Description": "Central Police Division HQ",
                    "POSTALCODE": "059818",
                },
                "geometry": {"type": "Point", "coordinates": [103.8502, 1.2865, 0.0]},
            },
            {
                "type": "Feature",
                "properties": {
                    "ID": "PST-002",
                    "Name": "Orchard Neighbourhood Police Centre",
                    "POSTALCODE": "238839",
                },
                "geometry": {"type": "Point", "coordinates": [103.8354, 1.3043, 0.0]},
            },
        ],
    }

    rows = source_config_module._parse_data_gov_response(
        json.dumps(payload),
        dataset_id="d_83525629a0051cffb0d3979b1cbfea96",
    )

    assert rows[0]["name"] == "Central Police Division HQ"
    assert rows[0]["external_id"] == "police-station:central-police-division-hq|059818"
    assert rows[0]["lat"] == pytest.approx(1.2865)
    assert rows[0]["lon"] == pytest.approx(103.8502)
    assert rows[1]["name"] == "Orchard Neighbourhood Police Centre"
    assert rows[1]["external_id"] == "PST-002"


def test_parse_data_gov_police_station_extracts_name_from_bldg_field() -> None:
    """The real SPF GeoJSON uses BLDG for station names, not Name/Description.

    After _parse_geojson lowercases property keys, the field becomes 'bldg'.
    The normalizer must recognise this field and use it as the station name
    instead of falling back to the numeric OBJECTID.
    """
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "OBJECTID": 1303,
                    "NO": "68",
                    "BLDG": "Tampines Neighbourhood Police Centre",
                    "TYPE": "Neighbourhood Police Centre",
                    "POSTALCODE": "529682",
                },
                "geometry": {"type": "Point", "coordinates": [103.9387, 1.3463, 0.0]},
            },
            {
                "type": "Feature",
                "properties": {
                    "OBJECTID": 1304,
                    "NO": "69",
                    "BLDG": "Tampines East Neighbourhood Police Post",
                    "TYPE": "Neighbourhood Police Post",
                    "POSTALCODE": "520263",
                },
                "geometry": {"type": "Point", "coordinates": [103.9511, 1.3533, 0.0]},
            },
        ],
    }

    rows = source_config_module._parse_data_gov_response(
        json.dumps(payload),
        dataset_id="d_83525629a0051cffb0d3979b1cbfea96",
    )

    assert rows[0]["name"] == "Tampines Neighbourhood Police Centre"
    assert rows[0]["external_id"] == "police-station:tampines-neighbourhood-police-centre|529682"
    assert rows[0]["lat"] == pytest.approx(1.3463)
    assert rows[0]["lon"] == pytest.approx(103.9387)
    # The numeric OBJECTID must NOT be used as the name
    assert rows[0]["name"] != "1303"

    assert rows[1]["name"] == "Tampines East Neighbourhood Police Post"
    assert rows[1]["external_id"] == "police-station:tampines-east-neighbourhood-police-post|520263"


async def test_dispatch_routes_data_gov_police_station_without_geocoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _make_data_gov_source()

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/initiate-download"):
            return httpx.Response(
                200,
                content=json.dumps({"data": {"url": "https://example.com/police.geojson"}}).encode(),
                request=request,
            )
        if path.endswith("/poll-download"):
            return httpx.Response(
                200,
                content=json.dumps({"data": {"url": "https://example.com/police.geojson"}}).encode(),
                request=request,
            )
        if str(request.url) == "https://example.com/police.geojson":
            body = json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {
                                "Description": "Bukit Merah Neighbourhood Police Centre",
                                "POSTALCODE": "159467",
                            },
                            "geometry": {
                                "type": "Point",
                                "coordinates": [103.8198, 1.2834, 0.0],
                            },
                        }
                    ],
                }
            )
            return httpx.Response(200, content=body.encode(), request=request)
        return httpx.Response(404, content=b"not found", request=request)

    def _unexpected_geocoder() -> Any:
        raise AssertionError("geocoder should not be used for police_station data.gov payloads")

    monkeypatch.setattr(source_config_module, "create_geocoding_service", _unexpected_geocoder)

    with _patch_client(handler):
        result = await load_source_payload_async(source, api_key="test-key")

    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["name"] == "Bukit Merah Neighbourhood Police Centre"
    assert (
        result[0]["external_id"]
        == "police-station:bukit-merah-neighbourhood-police-centre|159467"
    )
    assert result[0]["lat"] == pytest.approx(1.2834)
    assert result[0]["lon"] == pytest.approx(103.8198)


async def test_dispatch_routes_data_gov_school_geocodes_with_bounded_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _make_data_gov_source(
        source_name="data_gov_school_test",
        adapter="school",
        dataset_id="d_688b934f82c1059ed0a6993d2a829089",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/initiate-download"):
            return httpx.Response(
                200,
                content=json.dumps({"data": {"url": "https://example.com/schools.csv"}}).encode(),
                request=request,
            )
        if path.endswith("/poll-download"):
            return httpx.Response(
                200,
                content=json.dumps({"data": {"url": "https://example.com/schools.csv"}}).encode(),
                request=request,
            )
        if str(request.url) == "https://example.com/schools.csv":
            body = "\n".join(
                [
                    "school_code,school_name,address,postal_code",
                    "SCH-001,Alpha Primary School,1 Test Street,123456",
                    ",Ghost School,404 Missing Road,654321",
                ]
            )
            return httpx.Response(200, content=body.encode(), request=request)
        return httpx.Response(404, content=b"not found", request=request)

    class _FakeGeocoder:
        def __init__(self) -> None:
            self.calls: list[tuple[str | None, str | None]] = []

        async def resolve(self, _session: Any, *, project: str | None, address: str | None) -> Any:
            self.calls.append((project, address))
            if project == "Alpha Primary School":
                return SimpleNamespace(lat=1.3211, lon=103.8123)
            return None

        async def close(self) -> None:
            return None

    sleep_delays: list[float] = []

    async def _fake_sleep(delay: float) -> None:
        sleep_delays.append(delay)

    geocoder = _FakeGeocoder()
    monkeypatch.setattr(source_config_module, "create_geocoding_service", lambda: geocoder)
    monkeypatch.setattr(source_config_module.random, "uniform", lambda _a, _b: 0.0)
    monkeypatch.setattr(source_config_module.asyncio, "sleep", _fake_sleep)

    load_report: dict[str, Any] = {}
    with _patch_client(handler):
        result = await load_source_payload_async(
            source,
            api_key="test-key",
            session=_UNUSED_ASYNC_SESSION,
            load_report=load_report,
        )

    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["name"] == "Alpha Primary School"
    assert result[0]["external_id"] == "SCH-001"
    assert result[0]["lat"] == pytest.approx(1.3211)
    assert result[0]["lon"] == pytest.approx(103.8123)
    assert any(
        project == "Alpha Primary School" and address and "123456" in address
        for project, address in geocoder.calls
    )
    assert load_report["school_geocoding"] == {
        "input_count": 2,
        "geocoded_count": 1,
        "retry_passes": 3,
        "unresolved_names": ["Ghost School"],
        "status": "degraded",
    }
    assert sleep_delays == [1.0, 2.0]


async def test_dispatch_routes_data_gov_school_requires_session_for_geocoding() -> None:
    source = _make_data_gov_source(
        source_name="data_gov_school_test",
        adapter="school",
        dataset_id="d_688b934f82c1059ed0a6993d2a829089",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/initiate-download"):
            return httpx.Response(
                200,
                content=json.dumps({"data": {"url": "https://example.com/schools.csv"}}).encode(),
                request=request,
            )
        if str(request.url) == "https://example.com/schools.csv":
            body = "\n".join(
                [
                    "school_code,school_name,address,postal_code",
                    "SCH-001,Alpha Primary School,1 Test Street,123456",
                ]
            )
            return httpx.Response(200, content=body.encode(), request=request)
        return httpx.Response(404, content=b"not found", request=request)

    with _patch_client(handler), pytest.raises(ValueError, match="requires an AsyncSession"):
        await load_source_payload_async(source, api_key="test-key")


@pytest.mark.parametrize(
    ("dataset_id", "adapter", "name_field", "name_value", "expected_external_id"),
    [
        (
            "d_61eefab99958fd70e6aab17320a71f1c",
            "preschool",
            "preschool_name",
            "Happy Preschool Centre",
            "preschool:happy-preschool-centre|111222",
        ),
        (
            "d_5d668e3f544335f8028f546827b773b4",
            "childcare",
            "childcare_name",
            "Care Childcare Hub",
            "childcare:care-childcare-hub|222333",
        ),
    ],
)
async def test_dispatch_routes_data_gov_education_builds_deterministic_external_ids(
    monkeypatch: pytest.MonkeyPatch,
    dataset_id: str,
    adapter: str,
    name_field: str,
    name_value: str,
    expected_external_id: str,
) -> None:
    source = _make_data_gov_source(
        source_name=f"data_gov_{adapter}_test",
        adapter=adapter,
        dataset_id=dataset_id,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/initiate-download"):
            return httpx.Response(
                200,
                content=json.dumps({"data": {"url": "https://example.com/education.csv"}}).encode(),
                request=request,
            )
        if str(request.url) == "https://example.com/education.csv":
            body = "\n".join(
                [
                    f"{name_field},address,postal_code",
                    f"{name_value},2 Education Street,{expected_external_id.split('|')[-1]}",
                ]
            )
            return httpx.Response(200, content=body.encode(), request=request)
        return httpx.Response(404, content=b"not found", request=request)

    class _FakeGeocoder:
        async def resolve(self, _session: Any, *, project: str | None, address: str | None) -> Any:
            if project == name_value:
                return SimpleNamespace(lat=1.3055, lon=103.7991)
            return None

        async def close(self) -> None:
            return None

    monkeypatch.setattr(source_config_module, "create_geocoding_service", lambda: _FakeGeocoder())

    with _patch_client(handler):
        result = await load_source_payload_async(
            source,
            api_key="test-key",
            session=_UNUSED_ASYNC_SESSION,
        )

    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["name"] == name_value
    assert result[0]["external_id"] == expected_external_id
    assert result[0]["lat"] == pytest.approx(1.3055)
    assert result[0]["lon"] == pytest.approx(103.7991)


# ---------------------------------------------------------------------------
# Dispatch: load_source_payload_async routes lta_datamall_api correctly
# ---------------------------------------------------------------------------


async def test_dispatch_routes_lta_datamall_api() -> None:
    """load_source_payload_async must call the LTA fetcher for lta_datamall_api sources."""
    source = _make_lta_source()
    records = [{"BusStopCode": "01012", "RoadName": "Victoria St"}]

    with _patch_client(_make_handler([records])):
        result = await load_source_payload_async(source, api_key="test-key")

    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["BusStopCode"] == "01012"


async def test_dispatch_raises_for_unknown_extraction_method() -> None:
    source = GeoSourceDefinition(
        source_name="bad_source",
        adapter="bus_stop",
        extraction_method="unknown_method",
        dataset_id="BusStops",
    )
    with pytest.raises(ValueError, match="Unsupported extraction method 'unknown_method'"):
        await load_source_payload_async(source, api_key="test-key")


# ---------------------------------------------------------------------------
# Dispatch: load_source_payload_async routes onemap_themes_api correctly
# ---------------------------------------------------------------------------


async def test_dispatch_routes_onemap_themes_api() -> None:
    """load_source_payload_async must call the OneMap Themes fetcher."""
    source = _make_onemap_source()
    captured_headers: list[str] = []
    captured_query_names: list[str | None] = []
    captured_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.append(request.headers.get("authorization", ""))
        captured_query_names.append(request.url.params.get("queryName"))
        captured_urls.append(str(request.url).split("?")[0])
        body = json.dumps(
            {
                "SrchResults": [
                    {"FeatCount": "2"},
                    {
                        "NAME": "Marina Square",
                        "ADDRESSPOSTALCODE": "039594",
                        "LatLng": "1.291211,103.857925",
                    },
                    {
                        "NAME": "Suntec City",
                        "ADDRESSPOSTALCODE": "038983",
                        "LatLng": "1.293500,103.857200",
                    },
                ]
            }
        )
        return httpx.Response(200, content=body.encode(), request=request)

    with _patch_client(handler):
        result = await load_source_payload_async(source, api_key="onemap-test-token")

    assert isinstance(result, list)
    assert len(result) == 2
    assert captured_headers[0] == "Bearer onemap-test-token"
    assert captured_query_names[0] == "shopping_malls"
    assert captured_urls[0] == f"{ONEMAP_THEMES_BASE_URL}/retrieveTheme"

    first = result[0]
    assert first["id"] == "039594"
    assert first["name"] == "Marina Square"
    assert first["lat"] == pytest.approx(1.291211)
    assert first["lon"] == pytest.approx(103.857925)


async def test_fetch_onemap_themes_raises_when_api_key_empty() -> None:
    source = _make_onemap_source()
    with pytest.raises(ValueError, match="ONEMAP themes API token"):
        await load_source_payload_async(source, api_key="")


async def test_dispatch_routes_wikipedia_hospitals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _make_wikipedia_hospital_source()

    wikitext = "\n".join(
        [
            "==Public hospitals==",
            "* [[Singapore General Hospital]]",
            "* [[Tan Tock Seng Hospital]]",
            "* [[Singapore General Hospital]]",
            "* [[Ministry of Health (Singapore)|Ministry of Health]]",
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.dumps({"parse": {"wikitext": wikitext}})
        return httpx.Response(200, content=body.encode(), request=request)

    class _FakeGeocoder:
        async def resolve(self, _session: Any, *, project: str | None, address: str | None) -> Any:
            if project == "Singapore General Hospital":
                return SimpleNamespace(lat=1.2783, lon=103.8331)
            if project == "Tan Tock Seng Hospital":
                return SimpleNamespace(lat=1.3214, lon=103.8452)
            return None

        async def close(self) -> None:
            return None

    monkeypatch.setattr(
        source_config_module,
        "create_geocoding_service",
        lambda: _FakeGeocoder(),
    )

    with _patch_client(handler):
        result = await load_source_payload_async(source, session=_UNUSED_ASYNC_SESSION)

    assert isinstance(result, list)
    assert len(result) == 2
    assert {row["name"] for row in result} == {
        "Singapore General Hospital",
        "Tan Tock Seng Hospital",
    }
    assert all(str(row["id"]).startswith("wiki-sg-hospital:") for row in result)
    assert all(isinstance(row["lat"], float) for row in result)
    assert all(isinstance(row["lon"], float) for row in result)
    assert all(row["lifecycle_state"] == "operational" for row in result)


async def test_dispatch_routes_wikipedia_hospitals_extracts_from_wikitable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Wikipedia hospital page uses wikitables — extraction must handle them."""
    source = _make_wikipedia_hospital_source()

    wikitext = "\n".join(
        [
            "==Acute hospitals==",
            '{| class="wikitable sortable"',
            "|-",
            "!Name",
            "!Opened",
            "|-",
            "|[[Changi General Hospital]]",
            "|1998",
            "|-",
            "|[[KK Women's and Children's Hospital]]",
            "|1858",
            "|-",
            "|[[Thomson Medical Centre]]",
            "|1979",
            "|}",
            "== Psychiatric hospital ==",
            '{| class="wikitable"',
            "|-",
            "|[[Institute of Mental Health (Singapore)|Institute of Mental Health]]",
            "|1841",
            "|}",
            "==Defunct hospitals==",
            "* [[Toa Payoh Hospital]]: Merged in 1997",
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.dumps({"parse": {"wikitext": wikitext}})
        return httpx.Response(200, content=body.encode(), request=request)

    class _FakeGeocoder:
        async def resolve(
            self, _session: Any, *, project: str | None, address: str | None
        ) -> Any:
            coords = {
                "Changi General Hospital": (1.3377, 103.9428),
                "KK Women's and Children's Hospital": (1.3098, 103.8460),
                "Thomson Medical Centre": (1.3218, 103.8381),
                "Institute of Mental Health": (1.3791, 103.8754),
            }
            if project and project in coords:
                lat, lon = coords[project]
                return SimpleNamespace(lat=lat, lon=lon)
            return None

        async def close(self) -> None:
            return None

    monkeypatch.setattr(
        source_config_module,
        "create_geocoding_service",
        lambda: _FakeGeocoder(),
    )

    with _patch_client(handler):
        result = await load_source_payload_async(source, session=_UNUSED_ASYNC_SESSION)

    assert isinstance(result, list)
    names = {row["name"] for row in result}
    # All four should be extracted (including non-"hospital" keyword ones)
    assert names == {
        "Changi General Hospital",
        "KK Women's and Children's Hospital",
        "Thomson Medical Centre",
        "Institute of Mental Health",
    }
    # Defunct hospital should NOT be included
    assert "Toa Payoh Hospital" not in names
    assert all(str(row["id"]).startswith("wiki-sg-hospital:") for row in result)


async def test_wikipedia_hospitals_retries_with_exponential_backoff_and_jitter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _make_wikipedia_hospital_source()
    wikitext = "* [[Retry Hospital]]"

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.dumps({"parse": {"wikitext": wikitext}})
        return httpx.Response(200, content=body.encode(), request=request)

    class _FakeGeocoder:
        async def resolve(self, _session: Any, *, project: str | None, address: str | None) -> Any:
            if project == "Retry Hospital" and address == "Retry Hospital hospital, Singapore":
                return SimpleNamespace(lat=1.3005, lon=103.8005)
            return None

        async def close(self) -> None:
            return None

    sleep_delays: list[float] = []

    async def _fake_sleep(delay: float) -> None:
        sleep_delays.append(delay)

    monkeypatch.setattr(source_config_module, "create_geocoding_service", lambda: _FakeGeocoder())
    monkeypatch.setattr(source_config_module.random, "uniform", lambda _a, _b: 0.5)
    monkeypatch.setattr(source_config_module.asyncio, "sleep", _fake_sleep)

    load_report: dict[str, Any] = {}
    with _patch_client(handler):
        result = await load_source_payload_async(
            source,
            session=_UNUSED_ASYNC_SESSION,
            load_report=load_report,
        )

    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["name"] == "Retry Hospital"
    assert sleep_delays == [1.5]
    assert load_report["wikipedia_hospitals"] == {
        "extracted_count": 1,
        "geocoded_count": 1,
        "retry_passes": 2,
        "unresolved_names": [],
        "status": "success",
    }


async def test_dispatch_routes_wikipedia_shopping_malls_with_geocoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _make_wikipedia_source()

    wikitext = "\n".join(
        [
            "==Central==",
            "* [[Marina Square]]",
            "* [[Suntec City]]",
            "* [[Suntec City]]",
            "* [[City Square Mall (Singapore)|City Square Mall]]",
            "{{Singapore malls}}",
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.dumps({"parse": {"wikitext": wikitext}})
        return httpx.Response(200, content=body.encode(), request=request)

    class _FakeGeocoder:
        async def resolve(self, _session: Any, *, project: str | None, address: str | None) -> Any:
            if project == "Marina Square":
                return SimpleNamespace(lat=1.2912, lon=103.8579)
            if project == "Suntec City":
                return SimpleNamespace(lat=1.2952, lon=103.8587)
            if project == "City Square Mall":
                return SimpleNamespace(lat=1.3114, lon=103.8561)
            return None

        async def close(self) -> None:
            return None

    monkeypatch.setattr(
        source_config_module,
        "create_geocoding_service",
        lambda: _FakeGeocoder(),
    )

    with _patch_client(handler):
        result = await load_source_payload_async(
            source,
            session=_UNUSED_ASYNC_SESSION,
        )

    assert isinstance(result, list)
    assert len(result) == 3
    assert {row["name"] for row in result} == {
        "Marina Square",
        "Suntec City",
        "City Square Mall",
    }
    assert all(str(row["id"]).startswith("wiki-sg-mall:") for row in result)
    assert all(isinstance(row["lat"], float) for row in result)
    assert all(isinstance(row["lon"], float) for row in result)


async def test_wikipedia_shopping_mall_location_overrides_take_precedence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = _make_wikipedia_source()

    wikitext = "\n".join(
        [
            "==West==",
            "* [[Lot 1]]",
            "* [[Marina Square]]",
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.dumps({"parse": {"wikitext": wikitext}})
        return httpx.Response(200, content=body.encode(), request=request)

    override_path = tmp_path / "shopping_mall_location_overrides.yaml"
    override_path.write_text(
        "\n".join(
            [
                "overrides:",
                "  Lot 1:",
                "    lat: 1.3850739",
                "    lon: 103.7450166",
            ]
        )
    )
    monkeypatch.setattr(
        source_config_module,
        "_SHOPPING_MALL_LOCATION_OVERRIDES_PATH",
        override_path,
    )

    class _FakeGeocoder:
        def __init__(self) -> None:
            self.calls: list[tuple[str | None, str | None]] = []

        async def resolve(self, _session: Any, *, project: str | None, address: str | None) -> Any:
            self.calls.append((project, address))
            if project == "Marina Square":
                return SimpleNamespace(lat=1.2912, lon=103.8579)
            return None

        async def close(self) -> None:
            return None

    geocoder = _FakeGeocoder()
    monkeypatch.setattr(
        source_config_module,
        "create_geocoding_service",
        lambda: geocoder,
    )

    with _patch_client(handler):
        result = await load_source_payload_async(
            source,
            session=_UNUSED_ASYNC_SESSION,
        )

    assert isinstance(result, list)
    assert len(result) == 2
    rows_by_name = {row["name"]: row for row in result}
    assert rows_by_name["Lot 1"]["lat"] == pytest.approx(1.3850739)
    assert rows_by_name["Lot 1"]["lon"] == pytest.approx(103.7450166)
    assert rows_by_name["Marina Square"]["lat"] == pytest.approx(1.2912)
    assert rows_by_name["Marina Square"]["lon"] == pytest.approx(103.8579)
    assert all(project != "Lot 1" for project, _ in geocoder.calls)


async def test_wikipedia_shopping_mall_location_overrides_include_json_layer(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = _make_wikipedia_source()

    wikitext = "\n".join(
        [
            "==East==",
            "* [[Tampines 1]]",
            "* [[Marina Square]]",
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.dumps({"parse": {"wikitext": wikitext}})
        return httpx.Response(200, content=body.encode(), request=request)

    yaml_override_path = tmp_path / "shopping_mall_location_overrides.yaml"
    yaml_override_path.write_text("overrides: {}\n")
    json_override_path = tmp_path / "shopping_mall_location_overrides.json"
    json_override_path.write_text(
        json.dumps(
            {
                "overrides": {
                    "Tampines 1": {
                        "lat": 1.3542200,
                        "lon": 103.9451247,
                    }
                }
            }
        )
    )
    monkeypatch.setattr(
        source_config_module,
        "_SHOPPING_MALL_LOCATION_OVERRIDES_PATH",
        yaml_override_path,
    )
    monkeypatch.setattr(
        source_config_module,
        "_SHOPPING_MALL_LOCATION_OVERRIDES_JSON_PATH",
        json_override_path,
    )

    class _FakeGeocoder:
        def __init__(self) -> None:
            self.calls: list[tuple[str | None, str | None]] = []

        async def resolve(self, _session: Any, *, project: str | None, address: str | None) -> Any:
            self.calls.append((project, address))
            if project == "Marina Square":
                return SimpleNamespace(lat=1.2912, lon=103.8579)
            return None

        async def close(self) -> None:
            return None

    geocoder = _FakeGeocoder()
    monkeypatch.setattr(
        source_config_module,
        "create_geocoding_service",
        lambda: geocoder,
    )

    with _patch_client(handler):
        result = await load_source_payload_async(
            source,
            session=_UNUSED_ASYNC_SESSION,
        )

    assert isinstance(result, list)
    rows_by_name = {row["name"]: row for row in result}
    assert rows_by_name["Tampines 1"]["lat"] == pytest.approx(1.3542200)
    assert rows_by_name["Tampines 1"]["lon"] == pytest.approx(103.9451247)
    assert rows_by_name["Marina Square"]["lat"] == pytest.approx(1.2912)
    assert rows_by_name["Marina Square"]["lon"] == pytest.approx(103.8579)
    assert all(project != "Tampines 1" for project, _ in geocoder.calls)


async def test_wikipedia_shopping_malls_retries_unresolved_names_with_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _make_wikipedia_source()

    wikitext = "\n".join(
        [
            "==Central==",
            "* [[Marina Square]]",
            "* [[Suntec City]]",
            "{{Singapore malls}}",
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.dumps({"parse": {"wikitext": wikitext}})
        return httpx.Response(200, content=body.encode(), request=request)

    geocode_calls: list[tuple[str | None, str | None]] = []

    class _FakeGeocoder:
        async def resolve(self, _session: Any, *, project: str | None, address: str | None) -> Any:
            geocode_calls.append((project, address))
            if project == "Suntec City" and address == "Suntec City, Singapore":
                return SimpleNamespace(lat=1.2952, lon=103.8587)
            if project == "Marina Square" and address == "Marina Square shopping mall, Singapore":
                return SimpleNamespace(lat=1.2912, lon=103.8579)
            return None

        async def close(self) -> None:
            return None

    sleep_delays: list[float] = []

    async def _fake_sleep(delay: float) -> None:
        sleep_delays.append(delay)

    monkeypatch.setattr(
        source_config_module,
        "create_geocoding_service",
        lambda: _FakeGeocoder(),
    )
    monkeypatch.setattr(source_config_module.asyncio, "sleep", _fake_sleep)
    load_report: dict[str, Any] = {}

    with _patch_client(handler):
        result = await load_source_payload_async(
            source,
            session=_UNUSED_ASYNC_SESSION,
            load_report=load_report,
        )

    assert len(result) == 2
    assert sleep_delays == [source_config_module._WIKIPEDIA_GEOCODE_RETRY_DELAYS_SECONDS[0]]
    assert ("Marina Square", "Marina Square shopping mall, Singapore") in geocode_calls
    assert load_report["wikipedia_shopping_malls"]["retry_passes"] == 2
    assert load_report["wikipedia_shopping_malls"]["unresolved_names"] == []


async def test_wikipedia_shopping_malls_load_report_includes_unresolved_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _make_wikipedia_source()

    wikitext = "\n".join(
        [
            "==Central==",
            "* [[Marina Square]]",
            "* [[Suntec City]]",
            "* [[Ghost Mall]]",
            "{{Singapore malls}}",
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.dumps({"parse": {"wikitext": wikitext}})
        return httpx.Response(200, content=body.encode(), request=request)

    class _FakeGeocoder:
        async def resolve(self, _session: Any, *, project: str | None, address: str | None) -> Any:
            if project == "Marina Square" and address == "Marina Square, Singapore":
                return SimpleNamespace(lat=1.2912, lon=103.8579)
            if project == "Suntec City" and address == "Suntec City, Singapore":
                return SimpleNamespace(lat=1.2952, lon=103.8587)
            return None

        async def close(self) -> None:
            return None

    sleep_delays: list[float] = []

    async def _fake_sleep(delay: float) -> None:
        sleep_delays.append(delay)

    monkeypatch.setattr(
        source_config_module,
        "create_geocoding_service",
        lambda: _FakeGeocoder(),
    )
    monkeypatch.setattr(source_config_module.asyncio, "sleep", _fake_sleep)
    load_report: dict[str, Any] = {}

    with _patch_client(handler):
        result = await load_source_payload_async(
            source,
            session=_UNUSED_ASYNC_SESSION,
            load_report=load_report,
        )

    assert len(result) == 2
    assert sleep_delays == list(source_config_module._WIKIPEDIA_GEOCODE_RETRY_DELAYS_SECONDS)
    assert load_report["wikipedia_shopping_malls"] == {
        "extracted_count": 3,
        "geocoded_count": 2,
        "retry_passes": source_config_module._WIKIPEDIA_GEOCODE_MAX_PASSES,
        "unresolved_names": ["Ghost Mall"],
    }


async def test_fetch_wikipedia_shopping_malls_raises_when_session_missing() -> None:
    source = _make_wikipedia_source()
    with pytest.raises(ValueError, match="requires an AsyncSession"):
        await load_source_payload_async(source, session=None)


async def test_fetch_wikipedia_hospitals_raises_when_session_missing() -> None:
    source = _make_wikipedia_hospital_source()
    with pytest.raises(ValueError, match="requires an AsyncSession"):
        await load_source_payload_async(source, session=None)


def test_parse_source_definition_wikipedia_hospitals_requires_dataset_id() -> None:
    with pytest.raises(ValueError, match="dataset_id"):
        source_config_module._parse_source_definition(
            "hospital",
            {
                "source_name": "wikipedia_hospitals",
                "adapter": "hospital",
                "extraction_method": "wikipedia_hospitals",
            },
        )


# ---------------------------------------------------------------------------
# Missing api_key raises ValueError
# ---------------------------------------------------------------------------


async def test_fetch_lta_raises_when_api_key_empty() -> None:
    source = _make_lta_source()
    with pytest.raises(ValueError, match="LTA_DATAMALL_API_KEY"):
        await load_source_payload_async(source, api_key="")


async def test_fetch_lta_raises_when_api_key_default() -> None:
    source = _make_lta_source()
    # Default for api_key= kwarg is ""
    with pytest.raises(ValueError, match="LTA_DATAMALL_API_KEY"):
        await load_source_payload_async(source)


# ---------------------------------------------------------------------------
# Missing dataset_id raises ValueError
# ---------------------------------------------------------------------------


async def test_fetch_lta_raises_when_dataset_id_missing() -> None:
    source = GeoSourceDefinition(
        source_name="lta_no_id",
        adapter="bus_stop",
        extraction_method="lta_datamall_api",
        dataset_id=None,
    )
    with pytest.raises(ValueError, match="requires a dataset_id"):
        await load_source_payload_async(source, api_key="test-key")


# ---------------------------------------------------------------------------
# Pagination: stops when value array is empty
# ---------------------------------------------------------------------------


async def test_pagination_stops_on_empty_value_array() -> None:
    source = _make_lta_source()
    page1 = [{"BusStopCode": str(i)} for i in range(500)]
    page2 = [{"BusStopCode": str(i + 500)} for i in range(500)]

    with _patch_client(_make_handler([page1, page2])):
        result = await load_source_payload_async(source, api_key="test-key")

    assert len(result) == 1000


async def test_pagination_single_page() -> None:
    source = _make_lta_source()
    records = [{"BusStopCode": "01012"}]

    with _patch_client(_make_handler([records])):
        result = await load_source_payload_async(source, api_key="test-key")

    assert len(result) == 1


async def test_pagination_zero_records_on_first_page() -> None:
    """An empty first page should return an empty list."""
    source = _make_lta_source()

    with _patch_client(_make_handler([])):
        result = await load_source_payload_async(source, api_key="test-key")

    assert result == []


async def test_pagination_enforces_one_request_per_second(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _make_lta_source()
    page1 = [{"BusStopCode": str(i)} for i in range(500)]
    page2 = [{"BusStopCode": str(i + 500)} for i in range(2)]

    sleep_delays: list[float] = []

    async def _fake_sleep(delay: float) -> None:
        sleep_delays.append(delay)

    monkeypatch.setattr(source_config_module, "_LTA_DATAMALL_MIN_REQUEST_INTERVAL_SECONDS", 1.0)
    monkeypatch.setattr(source_config_module.asyncio, "sleep", _fake_sleep)

    with _patch_client(_make_handler([page1, page2])):
        await load_source_payload_async(source, api_key="test-key")

    # Two non-empty pages trigger two enforced waits before requests 2 and 3.
    assert len(sleep_delays) == 2
    assert all(delay >= 0.99 for delay in sleep_delays)


# ---------------------------------------------------------------------------
# $skip parameter increments correctly across pages
# ---------------------------------------------------------------------------


async def test_skip_parameter_increments_correctly() -> None:
    source = _make_lta_source(dataset_id="BusStops")
    page1 = [{"BusStopCode": str(i)} for i in range(500)]
    page2 = [{"BusStopCode": str(i + 500)} for i in range(3)]

    captured_skips: list[int | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        skip_param = request.url.params.get("$skip")
        captured_skips.append(int(skip_param) if skip_param is not None else None)
        page_index = len(captured_skips) - 1
        pages = [page1, page2]
        value = pages[page_index] if page_index < len(pages) else []
        body = json.dumps({"value": value})
        return httpx.Response(200, content=body.encode(), request=request)

    with _patch_client(handler):
        await load_source_payload_async(source, api_key="test-key")

    assert captured_skips[0] == 0
    assert captured_skips[1] == 500
    assert captured_skips[2] == 1000


# ---------------------------------------------------------------------------
# AccountKey header is sent correctly
# ---------------------------------------------------------------------------


async def test_account_key_header_sent() -> None:
    source = _make_lta_source(dataset_id="BusStops")
    api_key = "my-test-account-key"
    captured_keys: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_keys.append(request.headers.get("accountkey", ""))
        body = json.dumps({"value": []})
        return httpx.Response(200, content=body.encode(), request=request)

    with _patch_client(handler):
        await load_source_payload_async(source, api_key=api_key)

    assert len(captured_keys) >= 1
    assert captured_keys[0] == api_key


# ---------------------------------------------------------------------------
# URL construction uses dataset_id as endpoint suffix
# ---------------------------------------------------------------------------


async def test_url_constructed_from_dataset_id() -> None:
    source = _make_lta_source(dataset_id="BusRoutes")
    captured_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url).split("?")[0])
        body = json.dumps({"value": []})
        return httpx.Response(200, content=body.encode(), request=request)

    with _patch_client(handler):
        await load_source_payload_async(source, api_key="test-key")

    assert len(captured_urls) >= 1
    assert captured_urls[0] == f"{LTA_DATAMALL_BASE_URL}BusRoutes"


# ---------------------------------------------------------------------------
# HTTP errors (4xx/5xx) raise on the caller
# ---------------------------------------------------------------------------


async def test_http_4xx_raises() -> None:
    source = _make_lta_source()
    with _patch_client(_make_error_handler(404)), pytest.raises(httpx.HTTPStatusError):
        await load_source_payload_async(source, api_key="test-key")


async def test_http_5xx_raises() -> None:
    source = _make_lta_source()
    with _patch_client(_make_error_handler(503)), pytest.raises(httpx.HTTPStatusError):
        await load_source_payload_async(source, api_key="test-key")


# ---------------------------------------------------------------------------
# PascalCase field names are preserved (adapter normalises, not the fetcher)
# ---------------------------------------------------------------------------


async def test_pascal_case_fields_preserved() -> None:
    source = _make_lta_source()
    records = [{"BusStopCode": "01012", "RoadName": "Victoria St", "Description": "Opp AIA Twr"}]

    with _patch_client(_make_handler([records])):
        result = await load_source_payload_async(source, api_key="test-key")

    assert isinstance(result, list)
    assert "BusStopCode" in result[0]
    assert "RoadName" in result[0]
    # No lowercase transformation at this layer
    assert "bus_stop_code" not in result[0]
    assert "road_name" not in result[0]


# ---------------------------------------------------------------------------
# _parse_source_definition validates lta_datamall_api requires dataset_id
# ---------------------------------------------------------------------------


def test_parse_source_definition_lta_requires_dataset_id(tmp_path: Path) -> None:
    """Loading a YAML config with lta_datamall_api but no dataset_id should raise."""
    from main.geodata.source_config import load_geodata_source_policies

    config = {
        "datasets": {
            "bus_stop": {
                "primary": {
                    "source_name": "lta_live",
                    "adapter": "bus_stop",
                    "extraction_method": "lta_datamall_api",
                    # dataset_id intentionally missing
                },
                "fallbacks": [],
            },
            # Remaining keys with fixture stubs so validation doesn't fail elsewhere
            "train_station": {
                "primary": {
                    "source_name": "s",
                    "adapter": "train_station",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "train_station_exit": {
                "primary": {
                    "source_name": "s",
                    "adapter": "train_station_exit",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "bus_route": {
                "primary": {
                    "source_name": "s",
                    "adapter": "bus_route",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "bus_service": {
                "primary": {
                    "source_name": "s",
                    "adapter": "bus_service",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "hawker_centre": {
                "primary": {
                    "source_name": "s",
                    "adapter": "hawker_centre",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "shopping_mall": {
                "primary": {
                    "source_name": "s",
                    "adapter": "shopping_mall",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "supermarket": {
                "primary": {
                    "source_name": "s",
                    "adapter": "supermarket",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "sports_facility": {
                "primary": {
                    "source_name": "s",
                    "adapter": "sports_facility",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "school": {
                "primary": {
                    "source_name": "s",
                    "adapter": "school",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "preschool": {
                "primary": {
                    "source_name": "s",
                    "adapter": "preschool",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "childcare": {
                "primary": {
                    "source_name": "s",
                    "adapter": "childcare",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "hospital": {
                "primary": {
                    "source_name": "s",
                    "adapter": "hospital",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "park": {
                "primary": {
                    "source_name": "s",
                    "adapter": "park",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "police_station": {
                "primary": {
                    "source_name": "s",
                    "adapter": "police_station",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "transit_topology": {
                "primary": {
                    "source_name": "s",
                    "adapter": "transit_topology",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
        }
    }

    config_path = tmp_path / "geodata_sources.yaml"
    config_path.write_text(yaml.dump(config))

    with pytest.raises(ValueError, match="dataset_id"):
        load_geodata_source_policies(config_path)


def test_parse_source_definition_onemap_requires_dataset_id(tmp_path: Path) -> None:
    """Loading YAML with onemap_themes_api but no dataset_id should raise."""
    from main.geodata.source_config import load_geodata_source_policies

    config = {
        "datasets": {
            "shopping_mall": {
                "primary": {
                    "source_name": "onemap_shopping_malls",
                    "adapter": "shopping_mall",
                    "extraction_method": "onemap_themes_api",
                    # dataset_id intentionally missing
                },
                "fallbacks": [],
            },
            # Remaining keys with fixture stubs so validation doesn't fail elsewhere
            "train_station": {
                "primary": {
                    "source_name": "s",
                    "adapter": "train_station",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "train_station_exit": {
                "primary": {
                    "source_name": "s",
                    "adapter": "train_station_exit",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "bus_stop": {
                "primary": {
                    "source_name": "s",
                    "adapter": "bus_stop",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "bus_route": {
                "primary": {
                    "source_name": "s",
                    "adapter": "bus_route",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "bus_service": {
                "primary": {
                    "source_name": "s",
                    "adapter": "bus_service",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "hawker_centre": {
                "primary": {
                    "source_name": "s",
                    "adapter": "hawker_centre",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "supermarket": {
                "primary": {
                    "source_name": "s",
                    "adapter": "supermarket",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "sports_facility": {
                "primary": {
                    "source_name": "s",
                    "adapter": "sports_facility",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "school": {
                "primary": {
                    "source_name": "s",
                    "adapter": "school",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "preschool": {
                "primary": {
                    "source_name": "s",
                    "adapter": "preschool",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "childcare": {
                "primary": {
                    "source_name": "s",
                    "adapter": "childcare",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "hospital": {
                "primary": {
                    "source_name": "s",
                    "adapter": "hospital",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "park": {
                "primary": {
                    "source_name": "s",
                    "adapter": "park",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "police_station": {
                "primary": {
                    "source_name": "s",
                    "adapter": "police_station",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
            "transit_topology": {
                "primary": {
                    "source_name": "s",
                    "adapter": "transit_topology",
                    "extraction_method": "fixture_json",
                    "path": str(tmp_path / "fake.json"),
                },
                "fallbacks": [],
            },
        }
    }

    config_path = tmp_path / "geodata_sources.yaml"
    config_path.write_text(yaml.dump(config))

    with pytest.raises(ValueError, match="dataset_id"):
        load_geodata_source_policies(config_path)


# ---------------------------------------------------------------------------
# Task 1.8: Parametrized source-config tests — community facilities
# ---------------------------------------------------------------------------
# Verifies spec requirement: "Source policy is configured for each amenity family"
# Each entry: (dataset_key, expected_dataset_id, expected_extraction_method,
#              expected_fallback_source_name, expected_fallback_path_suffix)
@pytest.mark.parametrize(
    (
        "dataset_key",
        "expected_dataset_id",
        "expected_extraction_method",
        "expected_fallback_name",
        "expected_fallback_path",
    ),
    [
        (
            "school",
            "d_688b934f82c1059ed0a6993d2a829089",
            "data_gov_sg_api",
            "data_gov_sg_moe_schools_fixture",
            "schools.json",
        ),
        (
            "preschool",
            "d_61eefab99958fd70e6aab17320a71f1c",
            "data_gov_sg_api",
            "data_gov_sg_preschools_fixture",
            "preschools.json",
        ),
        (
            "childcare",
            "d_5d668e3f544335f8028f546827b773b4",
            "data_gov_sg_api",
            "data_gov_sg_childcare_centres_fixture",
            "childcare_centres.json",
        ),
        (
            "hospital",
            "https://en.wikipedia.org/wiki/List_of_hospitals_in_Singapore",
            "wikipedia_hospitals",
            "wikipedia_hospitals_fixture",
            "hospitals.json",
        ),
        (
            "police_station",
            "d_83525629a0051cffb0d3979b1cbfea96",
            "data_gov_sg_api",
            "data_gov_sg_police_stations_fixture",
            "police_stations.json",
        ),
    ],
)
def test_community_facility_source_policy_dataset_id_and_fallback(
    dataset_key: str,
    expected_dataset_id: str,
    expected_extraction_method: str,
    expected_fallback_name: str,
    expected_fallback_path: str,
) -> None:
    """Source policy for each community facility dataset has the correct dataset_id,
    extraction method, and fixture_json fallback (spec: tasks.md §1.8).
    """
    policies = load_geodata_source_policies()
    policy = policies[dataset_key]

    assert policy.primary.dataset_id == expected_dataset_id, (
        f"{dataset_key} primary.dataset_id mismatch"
    )
    assert policy.primary.extraction_method == expected_extraction_method, (
        f"{dataset_key} primary.extraction_method mismatch"
    )
    assert len(policy.fallbacks) == 1, f"{dataset_key} must have exactly one fallback"
    fallback = policy.fallbacks[0]
    assert fallback.source_name == expected_fallback_name, (
        f"{dataset_key} fallback.source_name mismatch"
    )
    assert fallback.extraction_method == "fixture_json", (
        f"{dataset_key} fallback must be fixture_json"
    )
    assert fallback.path is not None, f"{dataset_key} fallback must have a path"
    assert fallback.path.name == expected_fallback_path, (
        f"{dataset_key} fallback path mismatch"
    )


# ---------------------------------------------------------------------------
# Task 1.8: Extraction method registry — all six methods are dispatchable
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "extraction_method",
    [
        "fixture_json",
        "data_gov_sg_api",
        "lta_datamall_api",
        "shapefile",
        "wikipedia_shopping_malls",
        "wikipedia_hospitals",
    ],
)
async def test_extraction_method_registry_all_six_methods_are_recognized(
    extraction_method: str,
) -> None:
    """All six registered extraction methods are dispatchable — none raises
    ValueError('Unsupported extraction method') (spec: data-sources/spec.md
    section 'Extraction method registry', scenario 'All extraction methods are dispatchable').

    Each method may raise for other reasons (missing path, missing API key, etc.)
    but must NOT raise the generic 'Unsupported extraction method' sentinel.
    """
    source = GeoSourceDefinition(
        source_name="test_dispatch_check",
        adapter="bus_stop",
        extraction_method=extraction_method,
        dataset_id="BusStops",
        path=None,
    )
    try:
        await load_source_payload_async(source, api_key="")
    except ValueError as exc:
        assert "Unsupported extraction method" not in str(exc), (
            f"Extraction method '{extraction_method}' raised 'Unsupported extraction method': {exc}"
        )
    except Exception:
        # Any other exception (missing file, network, etc.) is acceptable.
        pass


# ---------------------------------------------------------------------------
# Task 2.6: Park GeoJSON normalization uses source coordinates directly
# ---------------------------------------------------------------------------


async def test_dispatch_routes_data_gov_park_uses_source_coordinates_without_geocoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Park rows from data.gov.sg GeoJSON use geometry coordinates directly —
    no geocoding service is invoked (spec: tasks.md §2.4, data-sources/spec.md
    §Geocoding contract — park/police-station use source lat/lon without geocoding).
    """
    source = GeoSourceDefinition(
        source_name="data_gov_parks_test",
        adapter="park",
        extraction_method="data_gov_sg_api",
        dataset_id="d_0542d48f0991541706b58059381a6eca",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/initiate-download"):
            return httpx.Response(
                200,
                content=json.dumps({"data": {"url": "https://example.com/parks.geojson"}}).encode(),
                request=request,
            )
        if str(request.url) == "https://example.com/parks.geojson":
            body = json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {
                                "park_id": "PARK-001",
                                "park_name": "East Coast Park",
                            },
                            "geometry": {
                                "type": "Point",
                                "coordinates": [103.9123, 1.3040, 0.0],
                            },
                        }
                    ],
                }
            )
            return httpx.Response(200, content=body.encode(), request=request)
        return httpx.Response(404, content=b"not found", request=request)

    def _unexpected_geocoder() -> Any:
        raise AssertionError("geocoder should not be invoked for park data.gov payloads")

    monkeypatch.setattr(source_config_module, "create_geocoding_service", _unexpected_geocoder)

    with _patch_client(handler):
        result = await load_source_payload_async(source, api_key="test-key")

    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["park_name"] == "East Coast Park"
    assert result[0]["lat"] == pytest.approx(1.3040)
    assert result[0]["lon"] == pytest.approx(103.9123)


# ---------------------------------------------------------------------------
# Task 2.6: Unresolved geocode marks row degraded and excludes it from results
# ---------------------------------------------------------------------------


async def test_non_coordinate_geocode_marks_unresolved_row_degraded_and_excludes_from_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When all geocoding attempts fail for a school row, it is marked degraded
    and excluded from the resolved publication payload (spec: tasks.md §2.5,
    data-sources/spec.md §Unresolved geocodes fail safe).
    """
    source = GeoSourceDefinition(
        source_name="data_gov_schools_test",
        adapter="school",
        extraction_method="data_gov_sg_api",
        dataset_id="d_688b934f82c1059ed0a6993d2a829089",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/initiate-download"):
            return httpx.Response(
                200,
                content=json.dumps({"data": {"url": "https://example.com/schools.csv"}}).encode(),
                request=request,
            )
        if str(request.url) == "https://example.com/schools.csv":
            body = "school_name,address,postal_code\nGhost Primary School,1 Ghost Road,999999"
            return httpx.Response(200, content=body.encode(), request=request)
        return httpx.Response(404, content=b"not found", request=request)

    class _AlwaysFailGeocoder:
        async def resolve(self, _session: Any, *, project: str | None, address: str | None) -> None:
            return None

        async def close(self) -> None:
            return None

    monkeypatch.setattr(
        source_config_module, "create_geocoding_service", lambda: _AlwaysFailGeocoder()
    )
    monkeypatch.setattr(source_config_module, "_NON_COORDINATE_GEOCODE_MAX_PASSES", 1)

    load_report: dict[str, Any] = {}
    # Use an AsyncMock session to bypass the session=None guard so the geocoding path is
    # actually exercised; degraded-row exclusion and load_report population only happen
    # after the geocoding loop runs.
    mock_session = AsyncMock()
    with _patch_client(handler):
        try:
            result = await load_source_payload_async(
                source, api_key="test-key", session=mock_session, load_report=load_report
            )
        except ValueError:
            # Acceptable: source raises when 0 records resolved after geocoding
            result = []

    # If rows were returned, none should be degraded (degraded rows excluded from results)
    rows: list[dict[str, Any]] = result if isinstance(result, list) else []
    for row in rows:
        assert row.get("lifecycle_state") != "degraded", "degraded rows must not appear in results"

    # The geocoding load_report is written under "{dataset_key}_geocoding" (i.e. "school_geocoding")
    school_report = load_report.get("school_geocoding", {})
    assert isinstance(school_report, dict), "load_report must contain school_geocoding entry"
    assert "unresolved_names" in school_report, "school_geocoding must record unresolved_names"
    assert "Ghost Primary School" in school_report["unresolved_names"]


# ---------------------------------------------------------------------------
# School mainlevel_code → subtype mapping
# ---------------------------------------------------------------------------

class TestMapSchoolMainlevelCode:
    """Test _map_school_mainlevel_code mapping."""

    def test_primary(self) -> None:
        from main.geodata.source_config import _map_school_mainlevel_code

        assert _map_school_mainlevel_code("PRIMARY") == "primary_school"

    def test_secondary(self) -> None:
        from main.geodata.source_config import _map_school_mainlevel_code

        assert _map_school_mainlevel_code("SECONDARY") == "secondary_school"

    def test_junior_college(self) -> None:
        from main.geodata.source_config import _map_school_mainlevel_code

        assert _map_school_mainlevel_code("JUNIOR COLLEGE") == "junior_college"

    def test_mixed_levels(self) -> None:
        from main.geodata.source_config import _map_school_mainlevel_code

        assert _map_school_mainlevel_code("MIXED LEVELS") == "mixed_level"

    def test_centralised_institute(self) -> None:
        from main.geodata.source_config import _map_school_mainlevel_code

        assert _map_school_mainlevel_code("CENTRALISED INSTITUTE") == "mixed_level"

    def test_none(self) -> None:
        from main.geodata.source_config import _map_school_mainlevel_code

        assert _map_school_mainlevel_code(None) == "mixed_level"

    def test_empty_string(self) -> None:
        from main.geodata.source_config import _map_school_mainlevel_code

        assert _map_school_mainlevel_code("") == "mixed_level"

    def test_case_insensitive(self) -> None:
        from main.geodata.source_config import _map_school_mainlevel_code

        assert _map_school_mainlevel_code("primary") == "primary_school"
        assert _map_school_mainlevel_code("Secondary") == "secondary_school"
        assert _map_school_mainlevel_code("Junior College") == "junior_college"

    def test_secondary_with_qualifier(self) -> None:
        from main.geodata.source_config import _map_school_mainlevel_code

        assert _map_school_mainlevel_code("SECONDARY (S1-S5)") == "secondary_school"
        assert _map_school_mainlevel_code("SECONDARY (S1-S4)") == "secondary_school"

    def test_mixed_level_with_qualifier(self) -> None:
        from main.geodata.source_config import _map_school_mainlevel_code

        assert _map_school_mainlevel_code("MIXED LEVEL (P1-S4)") == "mixed_level"
        assert _map_school_mainlevel_code("MIXED LEVEL (S1-JC2)") == "mixed_level"


def test_wikipedia_user_agent_identifies_property_agent_honestly() -> None:
    from main.geodata.source_config import _WIKIPEDIA_USER_AGENT

    assert "wikimedia.org" not in _WIKIPEDIA_USER_AGENT.lower()
    assert _WIKIPEDIA_USER_AGENT.startswith("PropertyAgent/")
    assert "Tzeusy/sg-property-map" in _WIKIPEDIA_USER_AGENT
