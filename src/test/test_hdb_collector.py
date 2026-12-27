"""Tests for HDB snapshot collection and run-context idempotency."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest

from main.collectors.hdb import (
    HDB_RENTAL_SOURCE_KEY,
    HDB_RESALE_SOURCE_KEY,
    HdbRunContext,
    HdbSnapshotCollector,
    HdbSourceCooldownError,
)


class _NoopRateLimiter:
    async def acquire(self) -> None:
        return None


def _sample_sources_config() -> dict[str, dict[str, Any]]:
    return {
        HDB_RENTAL_SOURCE_KEY: {
            "name": "HDB Rental",
            "type": "government",
            "compliance_mode": "api",
            "collection_strategy": "http",
            "base_url": "https://data.gov.sg",
            "rate_limit_rpm": 24,
            "source_identifier": "hdb-public-housing:d_c9f57187485a850908655db0e8cfe651",
            "dataset_id": "d_c9f57187485a850908655db0e8cfe651",
            "dataset_family": "rental",
            "extraction_method": "datastore_search",
            "refresh_cadence": "monthly",
            "license": {
                "name": "Singapore Open Data Licence",
                "url": "https://data.gov.sg/open-data-licence",
            },
            "required_columns": [
                "rent_approval_date",
                "town",
                "block",
                "street_name",
                "flat_type",
                "monthly_rent",
            ],
        },
        HDB_RESALE_SOURCE_KEY: {
            "name": "HDB Resale",
            "type": "government",
            "compliance_mode": "api",
            "collection_strategy": "http",
            "base_url": "https://data.gov.sg",
            "rate_limit_rpm": 24,
            "source_identifier": "hdb-public-housing:d_8b84c4ee58e3cfc0ece0d773c8ca6abc",
            "dataset_id": "d_8b84c4ee58e3cfc0ece0d773c8ca6abc",
            "dataset_family": "resale",
            "extraction_method": "datastore_search",
            "refresh_cadence": "monthly",
            "license": {
                "name": "Singapore Open Data Licence",
                "url": "https://data.gov.sg/open-data-licence",
            },
            "required_columns": [
                "month",
                "town",
                "flat_type",
                "block",
                "street_name",
                "storey_range",
                "floor_area_sqm",
                "flat_model",
                "lease_commence_date",
                "remaining_lease",
                "resale_price",
            ],
        },
    }


def _datastore_response(
    records: list[dict[str, Any]],
    *,
    total: int,
    fields: list[str] | None = None,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    request = httpx.Request("GET", "https://data.gov.sg/api/action/datastore_search")
    field_names = fields or list(records[0].keys() if records else [])
    payload = {
        "success": status_code == 200,
        "result": {
            "records": records,
            "total": total,
            "fields": [{"id": field} for field in field_names],
        },
    }
    return httpx.Response(
        status_code=status_code,
        json=payload,
        headers=headers,
        request=request,
    )


def _download_api_response(
    *,
    download_url: str | None,
    status_code: int = 200,
    request_url: str = "https://api-open.data.gov.sg/v1/public/api/datasets/test/initiate-download",
) -> httpx.Response:
    request = httpx.Request("GET", request_url)
    payload = {"code": 0, "data": {"status": "DOWNLOAD_SUCCESS"}}
    if download_url is not None:
        payload["data"]["url"] = download_url
    return httpx.Response(status_code=status_code, json=payload, request=request)


def _download_csv_response(
    content: str,
    *,
    status_code: int = 200,
    request_url: str = "https://signed.data.gov.sg/hdb.csv",
) -> httpx.Response:
    request = httpx.Request("GET", request_url)
    return httpx.Response(status_code=status_code, text=content, request=request)


@pytest.mark.asyncio
async def test_collect_all_fetches_row_level_hdb_snapshots_into_run_context() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get.side_effect = [
        _download_api_response(
            download_url="https://signed.data.gov.sg/rental.csv",
            request_url=(
                "https://api-open.data.gov.sg/v1/public/api/datasets/"
                "d_c9f57187485a850908655db0e8cfe651/initiate-download"
            ),
        ),
        _download_csv_response(
            "\n".join(
                [
                    "rent_approval_date,town,block,street_name,flat_type,monthly_rent",
                    "2025-01,QUEENSTOWN,1,COMMONWEALTH AVE,3 ROOM,3200",
                    "2025-02,QUEENSTOWN,2,COMMONWEALTH AVE,4 ROOM,3400",
                ]
            ),
            request_url="https://signed.data.gov.sg/rental.csv",
        ),
        _download_api_response(
            download_url="https://signed.data.gov.sg/resale.csv",
            request_url=(
                "https://api-open.data.gov.sg/v1/public/api/datasets/"
                "d_8b84c4ee58e3cfc0ece0d773c8ca6abc/initiate-download"
            ),
        ),
        _download_csv_response(
            "\n".join(
                [
                    "month,town,flat_type,block,street_name,storey_range,floor_area_sqm,flat_model,lease_commence_date,remaining_lease,resale_price",
                    (
                        "2025-01,ANG MO KIO,4 ROOM,123,ANG MO KIO AVE 3,"
                        "10 TO 12,92,Model A,2001,75 years 01 month,580000"
                    ),
                ]
            ),
            request_url="https://signed.data.gov.sg/resale.csv",
        ),
    ]

    collector = HdbSnapshotCollector(
        sources_config=_sample_sources_config(),
        client=client,
        rate_limiter=_NoopRateLimiter(),
    )
    run_context = HdbRunContext()

    result = await collector.collect(dataset="all", run_context=run_context)

    assert {item.source_key for item in result.dataset_results} == {
        HDB_RENTAL_SOURCE_KEY,
        HDB_RESALE_SOURCE_KEY,
    }
    assert run_context.snapshots[HDB_RENTAL_SOURCE_KEY].total_rows == 2
    assert run_context.snapshots[HDB_RESALE_SOURCE_KEY].total_rows == 1
    assert client.get.await_count == 4


@pytest.mark.asyncio
async def test_collect_dataset_skips_unchanged_rerun_using_dedup_keys() -> None:
    csv_content = "\n".join(
        [
            "rent_approval_date,town,block,street_name,flat_type,monthly_rent",
            "2025-01,QUEENSTOWN,1,COMMONWEALTH AVE,3 ROOM,3200",
        ]
    )
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get.side_effect = [
        _download_api_response(download_url="https://signed.data.gov.sg/run1.csv"),
        _download_csv_response(csv_content, request_url="https://signed.data.gov.sg/run1.csv"),
        _download_api_response(download_url="https://signed.data.gov.sg/run2.csv"),
        _download_csv_response(csv_content, request_url="https://signed.data.gov.sg/run2.csv"),
    ]
    collector = HdbSnapshotCollector(
        sources_config=_sample_sources_config(),
        client=client,
        rate_limiter=_NoopRateLimiter(),
    )
    run_context = HdbRunContext()

    first = await collector.collect(dataset="rental", run_context=run_context)
    second = await collector.collect(dataset="rental", run_context=run_context)

    assert first.dataset_results[0].ingested_count == 1
    assert first.dataset_results[0].skipped_duplicate_count == 0
    assert second.dataset_results[0].ingested_count == 0
    assert second.dataset_results[0].skipped_duplicate_count == 1
    assert (
        first.dataset_results[0].records[0].identity_key
        == second.dataset_results[0].records[0].identity_key
    )


@pytest.mark.asyncio
async def test_collect_dataset_retries_transient_http_status_then_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get.side_effect = [
        _download_api_response(
            download_url=None,
            status_code=500,
            request_url=(
                "https://api-open.data.gov.sg/v1/public/api/datasets/"
                "d_c9f57187485a850908655db0e8cfe651/initiate-download"
            ),
        ),
        _download_api_response(
            download_url="https://signed.data.gov.sg/retry.csv",
            request_url=(
                "https://api-open.data.gov.sg/v1/public/api/datasets/"
                "d_c9f57187485a850908655db0e8cfe651/initiate-download"
            ),
        ),
        _download_csv_response(
            "\n".join(
                [
                    "rent_approval_date,town,block,street_name,flat_type,monthly_rent",
                    "2025-01,QUEENSTOWN,1,COMMONWEALTH AVE,3 ROOM,3200",
                ]
            ),
            request_url="https://signed.data.gov.sg/retry.csv",
        ),
    ]
    sleep_mock = AsyncMock()
    monkeypatch.setattr("main.collectors.hdb.asyncio.sleep", sleep_mock)

    collector = HdbSnapshotCollector(
        sources_config=_sample_sources_config(),
        client=client,
        max_retries=1,
        rate_limiter=_NoopRateLimiter(),
    )

    result = await collector.collect(dataset="rental", run_context=HdbRunContext())

    assert result.dataset_results[0].ingested_count == 1
    assert client.get.await_count == 3
    sleep_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_collect_dataset_non_retryable_404_raises_without_retry() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get.return_value = _download_api_response(
        download_url=None,
        status_code=404,
        request_url=(
            "https://api-open.data.gov.sg/v1/public/api/datasets/"
            "d_c9f57187485a850908655db0e8cfe651/initiate-download"
        ),
    )
    collector = HdbSnapshotCollector(
        sources_config=_sample_sources_config(),
        client=client,
        max_retries=2,
        rate_limiter=_NoopRateLimiter(),
    )

    with pytest.raises(httpx.HTTPStatusError):
        await collector.collect(dataset="rental", run_context=HdbRunContext())

    # Download API failure triggers one fallback datastore request.
    assert client.get.await_count == 2


@pytest.mark.asyncio
async def test_collect_dataset_repeated_throttling_enters_cooldown() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get.return_value = _download_api_response(
        download_url=None,
        status_code=403,
        request_url=(
            "https://api-open.data.gov.sg/v1/public/api/datasets/"
            "d_c9f57187485a850908655db0e8cfe651/initiate-download"
        ),
    )
    collector = HdbSnapshotCollector(
        sources_config=_sample_sources_config(),
        client=client,
        max_retries=0,
        throttle_circuit_threshold=2,
        rate_limiter=_NoopRateLimiter(),
    )

    with pytest.raises(httpx.HTTPStatusError):
        await collector.collect(dataset="rental", run_context=HdbRunContext())

    collector._runtime_state_by_source[HDB_RENTAL_SOURCE_KEY].cooldown_until = 0.0

    with pytest.raises(httpx.HTTPStatusError):
        await collector.collect(dataset="rental", run_context=HdbRunContext())

    with pytest.raises(HdbSourceCooldownError):
        await collector.collect(dataset="rental", run_context=HdbRunContext())

    # Each failing attempt hits download API + fallback datastore before cooldown.
    assert client.get.await_count == 4


@pytest.mark.asyncio
async def test_collect_dataset_polls_when_initiate_has_no_url() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get.side_effect = [
        _download_api_response(
            download_url=None,
            request_url=(
                "https://api-open.data.gov.sg/v1/public/api/datasets/"
                "d_c9f57187485a850908655db0e8cfe651/initiate-download"
            ),
        ),
        _download_api_response(
            download_url="https://signed.data.gov.sg/polled.csv",
            request_url=(
                "https://api-open.data.gov.sg/v1/public/api/datasets/"
                "d_c9f57187485a850908655db0e8cfe651/poll-download"
            ),
        ),
        _download_csv_response(
            "\n".join(
                [
                    "rent_approval_date,town,block,street_name,flat_type,monthly_rent",
                    "2025-01,QUEENSTOWN,1,COMMONWEALTH AVE,3 ROOM,3200",
                ]
            ),
            request_url="https://signed.data.gov.sg/polled.csv",
        ),
    ]

    collector = HdbSnapshotCollector(
        sources_config=_sample_sources_config(),
        client=client,
        poll_max_attempts=2,
        poll_interval_seconds=0,
        rate_limiter=_NoopRateLimiter(),
    )

    result = await collector.collect(dataset="rental", run_context=HdbRunContext())

    assert result.dataset_results[0].total_rows == 1
    assert client.get.await_count == 3


@pytest.mark.asyncio
async def test_collect_dataset_falls_back_to_datastore_when_download_api_fails() -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.get.side_effect = [
        _download_api_response(
            download_url="https://signed.data.gov.sg/missing.csv",
            request_url=(
                "https://api-open.data.gov.sg/v1/public/api/datasets/"
                "d_c9f57187485a850908655db0e8cfe651/initiate-download"
            ),
        ),
        _download_csv_response(
            "",
            status_code=403,
            request_url="https://signed.data.gov.sg/missing.csv",
        ),
        _datastore_response(
            [
                {
                    "rent_approval_date": "2025-01",
                    "town": "QUEENSTOWN",
                    "block": "1",
                    "street_name": "COMMONWEALTH AVE",
                    "flat_type": "3 ROOM",
                    "monthly_rent": "3200",
                }
            ],
            total=1,
        ),
    ]
    collector = HdbSnapshotCollector(
        sources_config=_sample_sources_config(),
        client=client,
        max_retries=0,
        rate_limiter=_NoopRateLimiter(),
    )

    result = await collector.collect(dataset="rental", run_context=HdbRunContext())

    assert result.dataset_results[0].total_rows == 1
    assert client.get.await_count == 3
