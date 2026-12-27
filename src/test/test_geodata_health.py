"""Tests for geodata freshness status and alerting operations."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from main.config.settings import Settings
from main.models.geodata_status import GeodataStatus
from main.services.geodata_health import (
    ALERT_INGESTION_DEGRADED,
    ALERT_SCHEMA_DRIFT,
    ALERT_STALE_DATASET,
    CADENCE_COMMUNITY_FACILITY,
    CADENCE_TRANSPORT,
    FRESHNESS_DEGRADED,
    FRESHNESS_FRESH,
    FRESHNESS_STALE,
    DataGovSgMetadataClient,
    DatasetMetadata,
    ensure_geodata_status_rows,
    list_geodata_statuses,
    refresh_geodata_status_for_bucket,
)


def _settings(**overrides: Any) -> Settings:
    settings = Settings(enable_telemetry=False)
    for key, value in overrides.items():
        setattr(settings, key, value)
    return settings


def _make_metadata(
    dataset_id: str,
    *,
    published_at: datetime,
    fingerprint_suffix: str = "v1",
) -> DatasetMetadata:
    return DatasetMetadata(
        dataset_id=dataset_id,
        published_at=published_at,
        schema_fingerprint=f"{dataset_id}-{fingerprint_suffix}",
        columns=("name", "lat", "lon"),
    )


@pytest.mark.asyncio
async def test_refresh_transport_bucket_sets_fresh_status(db_session: AsyncSession) -> None:
    now = datetime(2026, 2, 24, 1, 0, tzinfo=UTC).replace(tzinfo=None)
    published_at = now - timedelta(hours=2)

    async def fake_fetch(dataset_id: str) -> DatasetMetadata:
        return _make_metadata(dataset_id, published_at=published_at)

    statuses = await refresh_geodata_status_for_bucket(
        db_session,
        CADENCE_TRANSPORT,
        settings=_settings(),
        now=now,
        metadata_fetcher=fake_fetch,
    )

    assert len(statuses) == 2
    assert {status.family for status in statuses} == {"train_station", "bus_stop"}
    for status in statuses:
        assert status.fetched_at == now
        assert status.published_at == published_at
        assert status.freshness_state == FRESHNESS_FRESH
        assert ALERT_INGESTION_DEGRADED not in status.active_alerts


@pytest.mark.asyncio
async def test_refresh_marks_schema_drift_on_fingerprint_change(
    db_session: AsyncSession,
) -> None:
    now = datetime(2026, 2, 24, 2, 0, tzinfo=UTC).replace(tzinfo=None)

    async def first_fetch(dataset_id: str) -> DatasetMetadata:
        return _make_metadata(dataset_id, published_at=now, fingerprint_suffix="v1")

    async def second_fetch(dataset_id: str) -> DatasetMetadata:
        return _make_metadata(dataset_id, published_at=now, fingerprint_suffix="v2")

    await refresh_geodata_status_for_bucket(
        db_session,
        CADENCE_TRANSPORT,
        settings=_settings(),
        now=now,
        metadata_fetcher=first_fetch,
    )
    await refresh_geodata_status_for_bucket(
        db_session,
        CADENCE_TRANSPORT,
        settings=_settings(),
        now=now + timedelta(minutes=10),
        metadata_fetcher=second_fetch,
    )

    bus_stop = (
        await db_session.execute(
            select(GeodataStatus).where(GeodataStatus.family == "bus_stop")
        )
    ).scalar_one()
    assert ALERT_SCHEMA_DRIFT in bus_stop.active_alerts


@pytest.mark.asyncio
async def test_list_statuses_marks_stale_when_threshold_exceeded(
    db_session: AsyncSession,
) -> None:
    settings = _settings(geodata_transport_stale_after_hours=1)
    rows = await ensure_geodata_status_rows(db_session)
    transport_row = next(row for row in rows if row.family == "bus_stop")
    transport_row.freshness_state = FRESHNESS_FRESH
    transport_row.active_alerts = []
    transport_row.fetched_at = datetime(2026, 2, 24, 0, 0, tzinfo=UTC).replace(tzinfo=None)
    await db_session.flush()

    statuses = await list_geodata_statuses(
        db_session,
        settings=settings,
        now=datetime(2026, 2, 24, 2, 5, tzinfo=UTC).replace(tzinfo=None),
    )
    bus_stop = next(status for status in statuses if status.family == "bus_stop")
    assert bus_stop.freshness_state == FRESHNESS_STALE
    assert ALERT_STALE_DATASET in bus_stop.active_alerts


@pytest.mark.asyncio
async def test_refresh_marks_degraded_when_fetch_fails(db_session: AsyncSession) -> None:
    async def failing_fetch(_dataset_id: str) -> DatasetMetadata:
        raise RuntimeError("upstream unavailable")

    statuses = await refresh_geodata_status_for_bucket(
        db_session,
        CADENCE_TRANSPORT,
        settings=_settings(),
        metadata_fetcher=failing_fetch,
    )
    assert statuses
    for status in statuses:
        assert status.freshness_state == FRESHNESS_DEGRADED
        assert ALERT_INGESTION_DEGRADED in status.active_alerts
        assert status.last_error is not None


@pytest.mark.asyncio
async def test_ensure_geodata_rows_include_community_facility_families(
    db_session: AsyncSession,
) -> None:
    rows = await ensure_geodata_status_rows(db_session)
    rows_by_family = {row.family: row for row in rows}

    expected_configs = {
        "school": (
            "data_gov_sg_moe_schools",
            "d_688b934f82c1059ed0a6993d2a829089",
        ),
        "preschool": (
            "data_gov_sg_preschools",
            "d_61eefab99958fd70e6aab17320a71f1c",
        ),
        "childcare": (
            "data_gov_sg_childcare_centres",
            "d_5d668e3f544335f8028f546827b773b4",
        ),
        "hospital": (
            "wikipedia_hospitals",
            "https://en.wikipedia.org/wiki/List_of_hospitals_in_Singapore",
        ),
        "park": (
            "openstreetmap_parks",
            "snapshot:park",
        ),
        "police_station": (
            "data_gov_sg_police_stations",
            "d_83525629a0051cffb0d3979b1cbfea96",
        ),
    }

    assert {
        row.family for row in rows if row.cadence_bucket == CADENCE_COMMUNITY_FACILITY
    } == set(expected_configs)
    for family, (source_name, dataset_id) in expected_configs.items():
        row = rows_by_family[family]
        assert row.cadence_bucket == CADENCE_COMMUNITY_FACILITY
        assert row.source_name == source_name
        assert row.dataset_ids == [dataset_id]


@pytest.mark.asyncio
async def test_refresh_community_facility_bucket_processes_configured_rows(
    db_session: AsyncSession,
) -> None:
    now = datetime(2026, 2, 24, 4, 0, tzinfo=UTC).replace(tzinfo=None)
    published_at = now - timedelta(hours=1)

    async def fake_fetch(dataset_id: str) -> DatasetMetadata:
        return _make_metadata(dataset_id, published_at=published_at)

    statuses = await refresh_geodata_status_for_bucket(
        db_session,
        CADENCE_COMMUNITY_FACILITY,
        settings=_settings(),
        now=now,
        metadata_fetcher=fake_fetch,
    )

    assert len(statuses) == 6
    assert {status.family for status in statuses} == {
        "school",
        "preschool",
        "childcare",
        "hospital",
        "park",
        "police_station",
    }
    for status in statuses:
        assert status.fetched_at == now
        assert status.published_at == published_at
        assert status.freshness_state == FRESHNESS_FRESH
        assert ALERT_INGESTION_DEGRADED not in status.active_alerts


@pytest.mark.asyncio
async def test_data_gov_client_sends_api_key_header() -> None:
    captured_headers: dict[str, str] = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        for key, value in request.headers.items():
            captured_headers[key.lower()] = value
        return httpx.Response(
            status_code=200,
            json={
                "code": 0,
                "data": {
                    "lastUpdatedAt": "2026-02-23T10:06:43+08:00",
                    "columnMetadata": {"map": {"c1": "name", "c2": "lat", "c3": "lon"}},
                },
                "errorMsg": "",
            },
        )

    transport = httpx.MockTransport(_handler)
    http_client = httpx.AsyncClient(transport=transport, timeout=10.0)
    try:
        client = DataGovSgMetadataClient(
            api_key="test-key",
            client=http_client,
            min_interval_seconds=0.0,
        )
        metadata = await client.fetch_metadata("dataset-123")
    finally:
        await http_client.aclose()

    assert captured_headers.get("x-api-key") == "test-key"
    assert metadata.dataset_id == "dataset-123"
