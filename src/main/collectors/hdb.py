"""HDB data.gov.sg snapshot collector with safe retries and run-context dedup."""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import random
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

import httpx

from main.collectors.base import RateLimiter
from main.collectors.hdb_transactions import (  # noqa: F401
    HdbLocationResolutionStatus,
    HdbTransactionCollector,
    HdbTransactionSyncResult,
    resolve_hdb_town_centroid,
)
from main.config.logging import get_logger
from main.config.settings import get_settings
from main.geodata.baseline_ingestion import (
    compute_payload_fingerprint,
    compute_schema_fingerprint,
)
from main.services.hdb_source_registry import (
    HDB_RENTAL_SOURCE_KEY,
    HDB_RESALE_SOURCE_KEY,
    HdbSourceDefinition,
    enforce_hdb_schema_contract,
    load_hdb_source_definitions,
)

logger = get_logger(__name__, portal="HDB")

HdbDatasetScope = Literal["rental", "resale", "all"]

_DATASTORE_SEARCH_PATH = "/api/action/datastore_search"
_DATA_GOV_DOWNLOAD_BASE_URL = "https://api-open.data.gov.sg/v1/public/api/datasets"
_DEFAULT_PAGE_SIZE = 100
_DEFAULT_TIMEOUT_SECONDS = 30.0
_DEFAULT_RETRY_BASE_SECONDS = 1.0
_DEFAULT_RETRY_CAP_SECONDS = 60.0
_DEFAULT_MAX_RETRIES = 5
_DEFAULT_POLL_MAX_ATTEMPTS = 10
_DEFAULT_POLL_INTERVAL_SECONDS = 1.0
_TRANSIENT_HTTP_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
_THROTTLE_STATUS_CODES = frozenset({403, 429})
_THROTTLE_COOLDOWN_BASE_SECONDS = 60.0
_THROTTLE_COOLDOWN_CAP_SECONDS = 3600.0
_THROTTLE_CIRCUIT_MIN_COOLDOWN_SECONDS = 300.0
_THROTTLE_CIRCUIT_CAP_SECONDS = 3600.0
_TRANSIENT_EXCEPTIONS = (
    httpx.TimeoutException,
    httpx.TransportError,
    TimeoutError,
    ConnectionError,
    OSError,
)


@dataclass(slots=True, frozen=True)
class HdbSnapshotRecord:
    """One row from an HDB snapshot with deterministic dedup metadata."""

    identity_key: str
    content_fingerprint: str
    row: dict[str, Any]


@dataclass(slots=True, frozen=True)
class HdbDatasetSnapshot:
    """One fetched HDB dataset snapshot."""

    source_key: str
    source_identifier: str
    dataset_id: str
    dataset_family: str
    fetched_at: datetime
    schema_fingerprint: str
    payload_fingerprint: str
    total_rows: int
    ingested_count: int
    skipped_duplicate_count: int
    records: tuple[HdbSnapshotRecord, ...]


@dataclass(slots=True, frozen=True)
class HdbCollectionResult:
    """Aggregate result for one collector invocation."""

    dataset_results: tuple[HdbDatasetSnapshot, ...]


@dataclass(slots=True)
class HdbRunContext:
    """In-memory run context for HDB snapshot ingestion."""

    snapshots: dict[str, HdbDatasetSnapshot] = field(default_factory=dict)
    row_versions: dict[str, str] = field(default_factory=dict)
    payload_fingerprints: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class _RuntimeSourceState:
    """Runtime retry/cooldown state for one HDB dataset source."""

    cooldown_until: float = 0.0
    consecutive_throttle_failures: int = 0
    last_status_code: int | None = None


@dataclass(slots=True, frozen=True)
class _RuntimeSourceConfig:
    source: HdbSourceDefinition
    base_url: str
    rate_limit_rpm: int


class HdbSourceCooldownError(RuntimeError):
    """Raised when a source is currently in cooldown."""

    def __init__(self, *, source_key: str, cooldown_remaining_seconds: float) -> None:
        self.source_key = source_key
        self.cooldown_remaining_seconds = cooldown_remaining_seconds
        super().__init__(
            f"HDB source '{source_key}' is cooling down for "
            f"{cooldown_remaining_seconds:.2f}s"
        )


class _AcquireLimiter(Protocol):
    async def acquire(self) -> None: ...


class HdbSnapshotCollector:
    """Collect HDB rental/resale snapshots from data.gov.sg.

    Prefers the dataset download API (initiate/poll + single CSV fetch) for
    efficiency and falls back to CKAN datastore_search pagination when needed.
    """

    def __init__(
        self,
        *,
        sources_config: Mapping[str, Any] | None = None,
        api_key: str | None = None,
        client: httpx.AsyncClient | None = None,
        page_size: int = _DEFAULT_PAGE_SIZE,
        timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = _DEFAULT_MAX_RETRIES,
        retry_base_seconds: float = _DEFAULT_RETRY_BASE_SECONDS,
        retry_cap_seconds: float = _DEFAULT_RETRY_CAP_SECONDS,
        poll_max_attempts: int = _DEFAULT_POLL_MAX_ATTEMPTS,
        poll_interval_seconds: float = _DEFAULT_POLL_INTERVAL_SECONDS,
        throttle_circuit_threshold: int = 3,
        rate_limiter: _AcquireLimiter | None = None,
    ) -> None:
        effective_sources_config = dict(sources_config or get_settings().sources_config)
        source_definitions = load_hdb_source_definitions(effective_sources_config)
        self._sources_by_key = _build_runtime_sources(effective_sources_config, source_definitions)
        self._api_key = get_settings().data_gov_sg_api_key if api_key is None else api_key
        self._page_size = max(page_size, 1)
        self._max_retries = max(max_retries, 0)
        self._retry_base_seconds = max(retry_base_seconds, 0.0)
        self._retry_cap_seconds = max(retry_cap_seconds, self._retry_base_seconds)
        self._poll_max_attempts = max(poll_max_attempts, 1)
        self._poll_interval_seconds = max(poll_interval_seconds, 0.0)
        self._throttle_circuit_threshold = max(throttle_circuit_threshold, 1)
        self._runtime_state_by_source = {
            source_key: _RuntimeSourceState()
            for source_key in self._sources_by_key
        }
        if rate_limiter is None:
            min_rpm = min(source.rate_limit_rpm for source in self._sources_by_key.values())
            self._rate_limiter = RateLimiter(min_rpm)
        else:
            self._rate_limiter = rate_limiter
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout_seconds)

    async def close(self) -> None:
        """Close the underlying HTTP client when owned by the collector."""
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    async def collect(
        self,
        *,
        dataset: HdbDatasetScope = "all",
        run_context: HdbRunContext | None = None,
    ) -> HdbCollectionResult:
        """Collect one or both HDB datasets into the provided run context."""
        context = run_context or HdbRunContext()
        dataset_results: list[HdbDatasetSnapshot] = []
        for source_key in _source_keys_for_scope(dataset):
            source_config = self._sources_by_key[source_key]
            dataset_results.append(
                await self._collect_source(
                    source_key=source_key,
                    source_config=source_config,
                    run_context=context,
                )
            )
        return HdbCollectionResult(dataset_results=tuple(dataset_results))

    async def _collect_source(
        self,
        *,
        source_key: str,
        source_config: _RuntimeSourceConfig,
        run_context: HdbRunContext,
    ) -> HdbDatasetSnapshot:
        self._ensure_source_not_cooling_down(source_key)
        rows = await self._fetch_all_rows(source_key=source_key, source_config=source_config)
        enforce_hdb_schema_contract(source=source_config.source, rows=rows)

        records = _build_snapshot_records(source_config.source, rows)
        payload_rows = [record.row for record in records]
        payload_fingerprint = compute_payload_fingerprint(payload_rows)
        schema_fingerprint = compute_schema_fingerprint(
            {"fields": sorted({key for row in payload_rows for key in row})}
        )

        ingested_count = 0
        skipped_duplicate_count = 0
        for record in records:
            version_key = f"{source_key}:{record.identity_key}"
            previous_content = run_context.row_versions.get(version_key)
            if previous_content == record.content_fingerprint:
                skipped_duplicate_count += 1
                continue
            run_context.row_versions[version_key] = record.content_fingerprint
            ingested_count += 1

        dataset_snapshot = HdbDatasetSnapshot(
            source_key=source_key,
            source_identifier=source_config.source.source_identifier,
            dataset_id=source_config.source.dataset_id,
            dataset_family=source_config.source.dataset_family,
            fetched_at=datetime.now(UTC),
            schema_fingerprint=schema_fingerprint,
            payload_fingerprint=payload_fingerprint,
            total_rows=len(records),
            ingested_count=ingested_count,
            skipped_duplicate_count=skipped_duplicate_count,
            records=records,
        )
        run_context.snapshots[source_key] = dataset_snapshot
        run_context.payload_fingerprints[source_key] = payload_fingerprint
        self._record_request_success(source_key)
        return dataset_snapshot

    async def _fetch_all_rows(
        self,
        *,
        source_key: str,
        source_config: _RuntimeSourceConfig,
    ) -> list[dict[str, Any]]:
        try:
            return await self._fetch_rows_via_download_api(
                source_key=source_key,
                source_config=source_config,
            )
        except Exception as exc:
            logger.warning(
                "hdb_snapshot_download_fallback",
                source_key=source_key,
                dataset_id=source_config.source.dataset_id,
                error=str(exc),
            )
            return await self._fetch_all_rows_from_datastore(
                source_key=source_key,
                source_config=source_config,
            )

    async def _fetch_rows_via_download_api(
        self,
        *,
        source_key: str,
        source_config: _RuntimeSourceConfig,
    ) -> list[dict[str, Any]]:
        dataset_id = source_config.source.dataset_id
        headers = {"x-api-key": self._api_key} if self._api_key else None

        initiate_url = (
            f"{_DATA_GOV_DOWNLOAD_BASE_URL}/{dataset_id}/initiate-download"
        )
        initiate_payload = await self._request_json(
            source_key=source_key,
            source_config=source_config,
            url=initiate_url,
            headers=headers,
        )
        download_url = _extract_data_gov_download_url(initiate_payload)

        if not download_url:
            poll_url = f"{_DATA_GOV_DOWNLOAD_BASE_URL}/{dataset_id}/poll-download"
            for attempt in range(1, self._poll_max_attempts + 1):
                if self._poll_interval_seconds > 0:
                    await asyncio.sleep(self._poll_interval_seconds)
                poll_payload = await self._request_json(
                    source_key=source_key,
                    source_config=source_config,
                    url=poll_url,
                    headers=headers,
                )
                download_url = _extract_data_gov_download_url(poll_payload)
                if download_url:
                    break
                logger.debug(
                    "hdb_snapshot_poll_waiting",
                    source_key=source_key,
                    dataset_id=dataset_id,
                    attempt=attempt,
                    max_attempts=self._poll_max_attempts,
                )

        if not download_url:
            raise TimeoutError(
                "data.gov.sg download not ready after "
                f"{self._poll_max_attempts} polls for dataset {dataset_id}"
            )

        csv_content = await self._request_text(
            source_key=source_key,
            source_config=source_config,
            url=download_url,
        )
        rows = _parse_csv_rows(csv_content)
        if not rows:
            raise RuntimeError(
                f"HDB dataset {dataset_id} returned no rows via download API"
            )
        return rows

    async def _fetch_all_rows_from_datastore(
        self,
        *,
        source_key: str,
        source_config: _RuntimeSourceConfig,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        offset = 0
        total: int | None = None

        while total is None or offset < total:
            payload = await self._request_page(
                source_key=source_key,
                source_config=source_config,
                offset=offset,
            )
            result = payload.get("result")
            if not isinstance(result, Mapping):
                raise RuntimeError(
                    f"HDB dataset {source_config.source.dataset_id} returned invalid result payload"
                )
            page_rows = result.get("records")
            if not isinstance(page_rows, Sequence) or isinstance(page_rows, (str, bytes)):
                raise RuntimeError(
                    "HDB dataset "
                    f"{source_config.source.dataset_id} returned invalid records payload"
                )
            parsed_rows = [dict(row) for row in page_rows if isinstance(row, Mapping)]
            total_value = result.get("total")
            if not isinstance(total_value, int):
                raise RuntimeError(
                    f"HDB dataset {source_config.source.dataset_id} returned invalid total"
                )
            total = total_value
            rows.extend(parsed_rows)
            if not parsed_rows:
                break
            offset += len(parsed_rows)

        return rows

    async def _request_json(
        self,
        *,
        source_key: str,
        source_config: _RuntimeSourceConfig,
        url: str,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        attempts = 1 + self._max_retries
        last_error: Exception | None = None

        for attempt in range(1, attempts + 1):
            try:
                await self._rate_limiter.acquire()
                response = await self._client.get(url, params=params, headers=headers)
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, Mapping):
                    raise RuntimeError(
                        f"HDB dataset {source_config.source.dataset_id} returned non-object JSON"
                    )
                return dict(payload)
            except httpx.HTTPStatusError as exc:
                last_error = exc
                status_code = exc.response.status_code
                if status_code in _THROTTLE_STATUS_CODES:
                    self._record_throttle_failure(
                        source_key=source_key,
                        status_code=status_code,
                    )
                if status_code not in _TRANSIENT_HTTP_STATUS_CODES or attempt >= attempts:
                    raise
                delay = _compute_retry_delay(
                    attempt=attempt,
                    base_seconds=self._retry_base_seconds,
                    cap_seconds=self._retry_cap_seconds,
                    response=exc.response,
                )
                logger.warning(
                    "hdb_snapshot_retry",
                    source_key=source_key,
                    dataset_id=source_config.source.dataset_id,
                    attempt=attempt,
                    max_attempts=attempts,
                    delay_seconds=round(delay, 3),
                    status_code=status_code,
                    request_url=url,
                )
                await asyncio.sleep(delay)
            except _TRANSIENT_EXCEPTIONS as exc:
                last_error = exc
                if attempt >= attempts:
                    break
                delay = _compute_retry_delay(
                    attempt=attempt,
                    base_seconds=self._retry_base_seconds,
                    cap_seconds=self._retry_cap_seconds,
                )
                logger.warning(
                    "hdb_snapshot_retry_transport",
                    source_key=source_key,
                    dataset_id=source_config.source.dataset_id,
                    attempt=attempt,
                    max_attempts=attempts,
                    delay_seconds=round(delay, 3),
                    error=str(exc),
                    request_url=url,
                )
                await asyncio.sleep(delay)

        if last_error is None:
            raise RuntimeError(
                f"Unable to load HDB dataset {source_config.source.dataset_id}"
            )
        raise last_error

    async def _request_text(
        self,
        *,
        source_key: str,
        source_config: _RuntimeSourceConfig,
        url: str,
        headers: Mapping[str, str] | None = None,
    ) -> str:
        attempts = 1 + self._max_retries
        last_error: Exception | None = None

        for attempt in range(1, attempts + 1):
            try:
                await self._rate_limiter.acquire()
                response = await self._client.get(url, headers=headers)
                response.raise_for_status()
                return response.text
            except httpx.HTTPStatusError as exc:
                last_error = exc
                status_code = exc.response.status_code
                if status_code in _THROTTLE_STATUS_CODES:
                    self._record_throttle_failure(
                        source_key=source_key,
                        status_code=status_code,
                    )
                if status_code not in _TRANSIENT_HTTP_STATUS_CODES or attempt >= attempts:
                    raise
                delay = _compute_retry_delay(
                    attempt=attempt,
                    base_seconds=self._retry_base_seconds,
                    cap_seconds=self._retry_cap_seconds,
                    response=exc.response,
                )
                logger.warning(
                    "hdb_snapshot_retry",
                    source_key=source_key,
                    dataset_id=source_config.source.dataset_id,
                    attempt=attempt,
                    max_attempts=attempts,
                    delay_seconds=round(delay, 3),
                    status_code=status_code,
                    request_url=url,
                )
                await asyncio.sleep(delay)
            except _TRANSIENT_EXCEPTIONS as exc:
                last_error = exc
                if attempt >= attempts:
                    break
                delay = _compute_retry_delay(
                    attempt=attempt,
                    base_seconds=self._retry_base_seconds,
                    cap_seconds=self._retry_cap_seconds,
                )
                logger.warning(
                    "hdb_snapshot_retry_transport",
                    source_key=source_key,
                    dataset_id=source_config.source.dataset_id,
                    attempt=attempt,
                    max_attempts=attempts,
                    delay_seconds=round(delay, 3),
                    error=str(exc),
                    request_url=url,
                )
                await asyncio.sleep(delay)

        if last_error is None:
            raise RuntimeError(
                f"Unable to load HDB dataset {source_config.source.dataset_id}"
            )
        raise last_error

    async def _request_page(
        self,
        *,
        source_key: str,
        source_config: _RuntimeSourceConfig,
        offset: int,
    ) -> dict[str, Any]:
        url = f"{source_config.base_url.rstrip('/')}{_DATASTORE_SEARCH_PATH}"
        params = {
            "resource_id": source_config.source.dataset_id,
            "limit": self._page_size,
            "offset": offset,
        }
        headers = {"x-api-key": self._api_key} if self._api_key else None
        attempts = 1 + self._max_retries
        last_error: Exception | None = None

        for attempt in range(1, attempts + 1):
            try:
                await self._rate_limiter.acquire()
                response = await self._client.get(url, params=params, headers=headers)
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, Mapping):
                    raise RuntimeError(
                        f"HDB dataset {source_config.source.dataset_id} returned non-object JSON"
                    )
                if payload.get("success") is False:
                    raise RuntimeError(
                        "HDB dataset "
                        f"{source_config.source.dataset_id} reported unsuccessful response"
                    )
                return dict(payload)
            except httpx.HTTPStatusError as exc:
                last_error = exc
                status_code = exc.response.status_code
                if status_code in _THROTTLE_STATUS_CODES:
                    self._record_throttle_failure(source_key=source_key, status_code=status_code)
                if status_code not in _TRANSIENT_HTTP_STATUS_CODES or attempt >= attempts:
                    raise
                delay = _compute_retry_delay(
                    attempt=attempt,
                    base_seconds=self._retry_base_seconds,
                    cap_seconds=self._retry_cap_seconds,
                    response=exc.response,
                )
                logger.warning(
                    "hdb_snapshot_retry",
                    source_key=source_key,
                    dataset_id=source_config.source.dataset_id,
                    attempt=attempt,
                    max_attempts=attempts,
                    delay_seconds=round(delay, 3),
                    status_code=status_code,
                )
                await asyncio.sleep(delay)
            except _TRANSIENT_EXCEPTIONS as exc:
                last_error = exc
                if attempt >= attempts:
                    break
                delay = _compute_retry_delay(
                    attempt=attempt,
                    base_seconds=self._retry_base_seconds,
                    cap_seconds=self._retry_cap_seconds,
                )
                logger.warning(
                    "hdb_snapshot_retry_transport",
                    source_key=source_key,
                    dataset_id=source_config.source.dataset_id,
                    attempt=attempt,
                    max_attempts=attempts,
                    delay_seconds=round(delay, 3),
                    error=str(exc),
                )
                await asyncio.sleep(delay)

        if last_error is None:
            raise RuntimeError(
                f"Unable to load HDB dataset {source_config.source.dataset_id}"
            )
        raise last_error

    def _ensure_source_not_cooling_down(self, source_key: str) -> None:
        state = self._runtime_state_by_source[source_key]
        remaining = state.cooldown_until - time.monotonic()
        if remaining > 0:
            raise HdbSourceCooldownError(
                source_key=source_key,
                cooldown_remaining_seconds=remaining,
            )

    def _record_request_success(self, source_key: str) -> None:
        state = self._runtime_state_by_source[source_key]
        state.consecutive_throttle_failures = 0
        state.cooldown_until = 0.0
        state.last_status_code = None

    def _record_throttle_failure(self, *, source_key: str, status_code: int) -> None:
        state = self._runtime_state_by_source[source_key]
        state.consecutive_throttle_failures += 1
        state.last_status_code = status_code
        cooldown_seconds = min(
            _THROTTLE_COOLDOWN_BASE_SECONDS
            * (2 ** max(0, state.consecutive_throttle_failures - 1)),
            _THROTTLE_COOLDOWN_CAP_SECONDS,
        )
        if state.consecutive_throttle_failures >= self._throttle_circuit_threshold:
            circuit_cooldown = min(
                _THROTTLE_CIRCUIT_MIN_COOLDOWN_SECONDS
                * (
                    2
                    ** (
                        state.consecutive_throttle_failures
                        - self._throttle_circuit_threshold
                    )
                ),
                _THROTTLE_CIRCUIT_CAP_SECONDS,
            )
            cooldown_seconds = max(cooldown_seconds, circuit_cooldown)
        state.cooldown_until = max(
            state.cooldown_until,
            time.monotonic() + cooldown_seconds,
        )


def _source_keys_for_scope(scope: HdbDatasetScope) -> tuple[str, ...]:
    if scope == "rental":
        return (HDB_RENTAL_SOURCE_KEY,)
    if scope == "resale":
        return (HDB_RESALE_SOURCE_KEY,)
    if scope == "all":
        return (HDB_RENTAL_SOURCE_KEY, HDB_RESALE_SOURCE_KEY)
    raise ValueError(f"Unsupported HDB dataset scope: {scope}")


def _build_runtime_sources(
    sources_config: Mapping[str, Any],
    source_definitions: Mapping[str, HdbSourceDefinition],
) -> dict[str, _RuntimeSourceConfig]:
    runtime_sources: dict[str, _RuntimeSourceConfig] = {}
    for source_key, source in source_definitions.items():
        raw = sources_config.get(source_key)
        if not isinstance(raw, Mapping):
            raise ValueError(f"Missing HDB runtime source config for {source_key}")
        base_url = str(raw.get("base_url", "")).strip()
        if not base_url:
            raise ValueError(f"HDB source '{source_key}' is missing required field 'base_url'")
        rate_limit_rpm = raw.get("rate_limit_rpm")
        if not isinstance(rate_limit_rpm, int) or rate_limit_rpm <= 0:
            raise ValueError(
                f"HDB source '{source_key}' must provide a positive integer rate_limit_rpm"
            )
        runtime_sources[source_key] = _RuntimeSourceConfig(
            source=source,
            base_url=base_url,
            rate_limit_rpm=rate_limit_rpm,
        )
    return runtime_sources


def _build_snapshot_records(
    source: HdbSourceDefinition,
    rows: Sequence[Mapping[str, Any]],
) -> tuple[HdbSnapshotRecord, ...]:
    by_identity: dict[str, HdbSnapshotRecord] = {}
    for row in rows:
        canonical_row = _canonicalize_row(row)
        identity_key = _identity_key(source=source, row=canonical_row)
        content_fingerprint = _content_fingerprint(canonical_row)
        by_identity[identity_key] = HdbSnapshotRecord(
            identity_key=identity_key,
            content_fingerprint=content_fingerprint,
            row=canonical_row,
        )
    return tuple(by_identity[key] for key in sorted(by_identity))


def _canonicalize_row(row: Mapping[str, Any]) -> dict[str, Any]:
    canonical: dict[str, Any] = {}
    for key in sorted(row):
        value = row[key]
        if isinstance(value, str):
            canonical[key] = value.strip()
        else:
            canonical[key] = value
    return canonical


def _identity_key(*, source: HdbSourceDefinition, row: Mapping[str, Any]) -> str:
    if source.dataset_family == "rental":
        fields = (
            "rent_approval_date",
            "town",
            "block",
            "street_name",
            "flat_type",
        )
    else:
        fields = (
            "month",
            "town",
            "block",
            "street_name",
            "flat_type",
            "storey_range",
            "floor_area_sqm",
            "flat_model",
            "lease_commence_date",
        )
    identity_payload = {field: _normalize_identity_value(row.get(field)) for field in fields}
    digest_input = json.dumps(identity_payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()
    return f"{source.source_identifier}:{digest}"


def _normalize_identity_value(value: object) -> object:
    if isinstance(value, str):
        return value.strip().lower()
    return value


def _content_fingerprint(row: Mapping[str, Any]) -> str:
    digest_input = json.dumps(dict(row), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(digest_input.encode("utf-8")).hexdigest()


def _extract_data_gov_download_url(payload: Mapping[str, Any]) -> str | None:
    data = payload.get("data")
    if not isinstance(data, Mapping):
        return None
    raw = data.get("url")
    if not isinstance(raw, str):
        return None
    url = raw.strip()
    return url or None


def _parse_csv_rows(content: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(content))
    rows: list[dict[str, Any]] = []
    for row in reader:
        rows.append(dict(row))
    return rows


def _compute_retry_delay(
    *,
    attempt: int,
    base_seconds: float,
    cap_seconds: float,
    response: httpx.Response | None = None,
) -> float:
    retry_after = _parse_retry_after(response) if response is not None else None
    delay = min(base_seconds * (2 ** max(0, attempt - 1)), cap_seconds)
    if retry_after is not None:
        delay = max(delay, retry_after)
    return min(delay + random.uniform(0.0, 1.0), cap_seconds)


def _parse_retry_after(response: httpx.Response | None) -> float | None:
    if response is None:
        return None
    raw = response.headers.get("retry-after")
    if raw is None:
        return None
    try:
        return float(raw)
    except ValueError:
        return None
