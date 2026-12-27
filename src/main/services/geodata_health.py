"""Geodata freshness status and alerting operations."""

from __future__ import annotations

import asyncio
import hashlib
import random
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from main.config.logging import get_logger
from main.config.settings import Settings, get_settings
from main.models.geo_source_snapshot import GeoSourceSnapshot
from main.models.geodata_status import GeodataStatus

logger = get_logger(__name__, service="geodata_health")

FRESHNESS_FRESH = "fresh"
FRESHNESS_STALE = "stale"
FRESHNESS_DEGRADED = "degraded"

ALERT_SCHEMA_DRIFT = "schema_drift"
ALERT_STALE_DATASET = "stale_dataset"
ALERT_INGESTION_DEGRADED = "ingestion_degraded"

CADENCE_TRANSPORT = "transport"
CADENCE_FOOD_RETAIL = "food_retail"
CADENCE_SPORTS_FACILITY = "sports_facility"
CADENCE_COMMUNITY_FACILITY = "community_facility"

# Datasets with no upstream record of their own are judged by the last list loaded.
_SNAPSHOT_PREFIX = "snapshot:"
_DATA_GOV_BASE_URL = "https://api-production.data.gov.sg/v2/public/api/datasets"
_DATA_GOV_MIN_INTERVAL_SECONDS = 1.0
_MAX_RETRIES = 5
_RETRY_BASE_SECONDS = 1.0
_RETRY_CAP_SECONDS = 60.0
_TRANSIENT_STATUS_CODES = {408, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class FamilyMonitorConfig:
    family: str
    cadence_bucket: str
    source_name: str
    dataset_ids: tuple[str, ...]


@dataclass(frozen=True)
class DatasetMetadata:
    dataset_id: str
    published_at: datetime | None
    schema_fingerprint: str
    columns: tuple[str, ...]


@dataclass(frozen=True)
class CombinedMetadata:
    published_at: datetime | None
    schema_fingerprint: str
    dataset_summaries: list[dict[str, Any]]


_FAMILY_MONITOR_CONFIGS: tuple[FamilyMonitorConfig, ...] = (
    FamilyMonitorConfig(
        family="train_station",
        cadence_bucket=CADENCE_TRANSPORT,
        source_name="data.gov.sg",
        dataset_ids=(
            "d_b39d3a0871985372d7e1637193335da5",
            "d_222bfc84eb86c7c11994d02f8939da8d",
            "d_9a6bdc9d93bd041eb0cfbb6a8cb3248f",
        ),
    ),
    FamilyMonitorConfig(
        family="bus_stop",
        cadence_bucket=CADENCE_TRANSPORT,
        source_name="data.gov.sg",
        dataset_ids=("d_3f172c6feb3f4f92a2f47d93eed2908a",),
    ),
    FamilyMonitorConfig(
        family="hawker_centre",
        cadence_bucket=CADENCE_FOOD_RETAIL,
        source_name="data.gov.sg",
        dataset_ids=("d_4a086da0a5553be1d89383cd90d07ecd",),
    ),
    FamilyMonitorConfig(
        family="shopping_mall",
        cadence_bucket=CADENCE_FOOD_RETAIL,
        source_name="data.gov.sg",
        dataset_ids=("d_1b13d5e5fd8a8fd62ea87c905b109ec3",),
    ),
    FamilyMonitorConfig(
        family="supermarket",
        cadence_bucket=CADENCE_FOOD_RETAIL,
        source_name="openstreetmap_supermarkets",
        dataset_ids=("snapshot:supermarket",),
    ),
    FamilyMonitorConfig(
        family="sports_facility",
        cadence_bucket=CADENCE_SPORTS_FACILITY,
        source_name="data.gov.sg",
        dataset_ids=("d_2cfb0867cdeb2b7303068995699dc33b",),
    ),
    FamilyMonitorConfig(
        family="school",
        cadence_bucket=CADENCE_COMMUNITY_FACILITY,
        source_name="data_gov_sg_moe_schools",
        dataset_ids=("d_688b934f82c1059ed0a6993d2a829089",),
    ),
    FamilyMonitorConfig(
        family="preschool",
        cadence_bucket=CADENCE_COMMUNITY_FACILITY,
        source_name="data_gov_sg_preschools",
        dataset_ids=("d_61eefab99958fd70e6aab17320a71f1c",),
    ),
    FamilyMonitorConfig(
        family="childcare",
        cadence_bucket=CADENCE_COMMUNITY_FACILITY,
        source_name="data_gov_sg_childcare_centres",
        dataset_ids=("d_5d668e3f544335f8028f546827b773b4",),
    ),
    FamilyMonitorConfig(
        family="hospital",
        cadence_bucket=CADENCE_COMMUNITY_FACILITY,
        source_name="wikipedia_hospitals",
        dataset_ids=("https://en.wikipedia.org/wiki/List_of_hospitals_in_Singapore",),
    ),
    FamilyMonitorConfig(
        family="park",
        cadence_bucket=CADENCE_COMMUNITY_FACILITY,
        source_name="openstreetmap_parks",
        dataset_ids=("snapshot:park",),
    ),
    FamilyMonitorConfig(
        family="police_station",
        cadence_bucket=CADENCE_COMMUNITY_FACILITY,
        source_name="data_gov_sg_police_stations",
        dataset_ids=("d_83525629a0051cffb0d3979b1cbfea96",),
    ),
)

_FAMILY_CONFIG_BY_NAME = {cfg.family: cfg for cfg in _FAMILY_MONITOR_CONFIGS}


def _utcnow_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None

    if parsed.tzinfo is None:
        return parsed
    return parsed.astimezone(UTC).replace(tzinfo=None)


def _normalize_column_name(value: str) -> str:
    return value.strip().lower().replace(" ", "_")


def _hash_columns(columns: tuple[str, ...]) -> str:
    digest = hashlib.sha256()
    digest.update("|".join(columns).encode("utf-8"))
    return digest.hexdigest()


def _combine_metadata(metadata: list[DatasetMetadata]) -> CombinedMetadata:
    published_at_candidates = [m.published_at for m in metadata if m.published_at is not None]
    published_at = max(published_at_candidates) if published_at_candidates else None
    fingerprint_digest = hashlib.sha256()

    dataset_summaries: list[dict[str, Any]] = []
    for dataset in sorted(metadata, key=lambda item: item.dataset_id):
        fingerprint_digest.update(f"{dataset.dataset_id}:{dataset.schema_fingerprint}".encode())
        dataset_summaries.append(
            {
                "dataset_id": dataset.dataset_id,
                "published_at": dataset.published_at.isoformat() if dataset.published_at else None,
                "columns": list(dataset.columns),
            }
        )

    return CombinedMetadata(
        published_at=published_at,
        schema_fingerprint=fingerprint_digest.hexdigest(),
        dataset_summaries=dataset_summaries,
    )


def _stale_after(
    cadence_bucket: str,
    settings: Settings,
) -> timedelta:
    if cadence_bucket == CADENCE_TRANSPORT:
        return timedelta(hours=settings.geodata_transport_stale_after_hours)
    if cadence_bucket in (
        CADENCE_FOOD_RETAIL,
        CADENCE_SPORTS_FACILITY,
        CADENCE_COMMUNITY_FACILITY,
    ):
        return timedelta(hours=settings.geodata_food_retail_stale_after_hours)
    return timedelta(hours=settings.geodata_food_retail_stale_after_hours)


def _retry_backoff_seconds(attempt: int) -> float:
    exp_backoff = min(_RETRY_BASE_SECONDS * (2 ** (attempt - 1)), _RETRY_CAP_SECONDS)
    return exp_backoff + random.uniform(0.0, 1.0)


def _extract_columns(data_payload: dict[str, Any]) -> tuple[str, ...]:
    column_metadata = data_payload.get("columnMetadata")
    if not isinstance(column_metadata, dict):
        return ()

    names: list[str] = []

    mapping = column_metadata.get("map")
    if isinstance(mapping, dict):
        for value in mapping.values():
            if isinstance(value, str) and value.strip():
                names.append(_normalize_column_name(value))

    if not names:
        meta_mapping = column_metadata.get("metaMapping")
        if isinstance(meta_mapping, dict):
            for meta in meta_mapping.values():
                if not isinstance(meta, dict):
                    continue
                name = meta.get("name")
                if isinstance(name, str) and name.strip():
                    names.append(_normalize_column_name(name))

    return tuple(sorted(set(names)))


class DataGovSgMetadataClient:
    """HTTP client for data.gov.sg dataset metadata checks."""

    def __init__(
        self,
        *,
        api_key: str = "",
        client: httpx.AsyncClient | None = None,
        min_interval_seconds: float = _DATA_GOV_MIN_INTERVAL_SECONDS,
    ) -> None:
        self._api_key = api_key
        self._client = client or httpx.AsyncClient(timeout=30.0)
        self._owns_client = client is None
        self._min_interval_seconds = min_interval_seconds
        self._last_call = 0.0

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _respect_rate_limit(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_call
        if elapsed < self._min_interval_seconds:
            await asyncio.sleep(self._min_interval_seconds - elapsed)
        self._last_call = time.monotonic()

    async def fetch_metadata(self, dataset_id: str) -> DatasetMetadata:
        """Fetch and parse data.gov.sg dataset metadata."""
        url = f"{_DATA_GOV_BASE_URL}/{dataset_id}/metadata"
        headers = {"x-api-key": self._api_key} if self._api_key else None

        for attempt in range(1, _MAX_RETRIES + 1):
            await self._respect_rate_limit()
            try:
                response = await self._client.get(url, headers=headers)
                status_code = response.status_code
                if status_code in _TRANSIENT_STATUS_CODES and attempt < _MAX_RETRIES:
                    await asyncio.sleep(_retry_backoff_seconds(attempt))
                    continue
                response.raise_for_status()
                payload = response.json()
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code
                if status_code in _TRANSIENT_STATUS_CODES and attempt < _MAX_RETRIES:
                    await asyncio.sleep(_retry_backoff_seconds(attempt))
                    continue
                raise RuntimeError(
                    f"metadata fetch failed for {dataset_id} with HTTP {status_code}"
                ) from exc
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt < _MAX_RETRIES:
                    await asyncio.sleep(_retry_backoff_seconds(attempt))
                    continue
                raise RuntimeError(
                    f"metadata fetch transport failure for {dataset_id}: {exc}"
                ) from exc
            except ValueError as exc:
                raise RuntimeError(f"invalid metadata payload for {dataset_id}: {exc}") from exc

            if not isinstance(payload, dict):
                raise RuntimeError(f"unexpected metadata payload for {dataset_id}")

            code = payload.get("code")
            if code != 0:
                error_msg = payload.get("errorMsg", "unknown error")
                raise RuntimeError(f"metadata fetch failed for {dataset_id}: {error_msg}")

            data_payload = payload.get("data")
            if not isinstance(data_payload, dict):
                raise RuntimeError(f"metadata payload missing 'data' for {dataset_id}")

            columns = _extract_columns(data_payload)
            if not columns:
                raise RuntimeError(f"schema metadata missing columns for {dataset_id}")

            published_at = _parse_iso_datetime(
                data_payload.get("lastUpdatedAt") or data_payload.get("coverageEnd")
            )
            fingerprint = _hash_columns(columns)
            return DatasetMetadata(
                dataset_id=dataset_id,
                published_at=published_at,
                schema_fingerprint=fingerprint,
                columns=columns,
            )

        raise RuntimeError(f"metadata fetch exhausted retries for {dataset_id}")


async def _snapshot_metadata(session: AsyncSession, dataset_id: str) -> DatasetMetadata:
    dataset_key = dataset_id.removeprefix(_SNAPSHOT_PREFIX)
    latest = (
        await session.execute(
            select(GeoSourceSnapshot)
            .where(GeoSourceSnapshot.dataset_key == dataset_key)
            .order_by(GeoSourceSnapshot.fetched_at.desc(), GeoSourceSnapshot.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest is None or latest.status != "published":
        reason = latest.failure_reason if latest else "never loaded"
        raise RuntimeError(f"the last load of {dataset_key} failed: {reason}")
    return DatasetMetadata(
        dataset_id=dataset_id,
        published_at=latest.published_at,
        schema_fingerprint=latest.schema_fingerprint,
        columns=tuple(sorted(latest.schema_fields)),
    )


async def ensure_geodata_status_rows(session: AsyncSession) -> list[GeodataStatus]:
    """Ensure all configured families have a status row."""
    rows = list((await session.execute(select(GeodataStatus))).scalars().all())
    by_family = {row.family: row for row in rows}

    for config in _FAMILY_MONITOR_CONFIGS:
        row = by_family.get(config.family)
        if row is None:
            row = GeodataStatus(
                family=config.family,
                cadence_bucket=config.cadence_bucket,
                source_name=config.source_name,
                dataset_ids=list(config.dataset_ids),
                freshness_state=FRESHNESS_DEGRADED,
                active_alerts=[ALERT_INGESTION_DEGRADED],
                last_error="status_not_initialized",
            )
            session.add(row)
            by_family[config.family] = row
            continue

        row.cadence_bucket = config.cadence_bucket
        row.source_name = config.source_name
        row.dataset_ids = list(config.dataset_ids)

    await session.flush()
    refreshed_rows = list(
        (await session.execute(select(GeodataStatus).order_by(GeodataStatus.family)))
        .scalars()
        .all()
    )
    return refreshed_rows


def _log_alert_transitions(
    *,
    family: str,
    previous_alerts: set[str],
    next_alerts: set[str],
) -> None:
    for alert_type in sorted(next_alerts - previous_alerts):
        logger.warning("geodata_alert_triggered", family=family, alert_type=alert_type)
    for alert_type in sorted(previous_alerts - next_alerts):
        logger.info("geodata_alert_resolved", family=family, alert_type=alert_type)


def _apply_stale_state(
    status_row: GeodataStatus,
    *,
    settings: Settings,
    now: datetime,
    next_alerts: set[str],
) -> None:
    if status_row.freshness_state == FRESHNESS_DEGRADED:
        next_alerts.discard(ALERT_STALE_DATASET)
        return

    stale_threshold = _stale_after(status_row.cadence_bucket, settings)
    fetched_at = status_row.fetched_at
    if fetched_at is None or (now - fetched_at) > stale_threshold:
        status_row.freshness_state = FRESHNESS_STALE
        next_alerts.add(ALERT_STALE_DATASET)
        return

    status_row.freshness_state = FRESHNESS_FRESH
    next_alerts.discard(ALERT_STALE_DATASET)


async def refresh_geodata_status_for_bucket(
    session: AsyncSession,
    cadence_bucket: str,
    *,
    settings: Settings | None = None,
    now: datetime | None = None,
    metadata_fetcher: Any | None = None,
) -> list[GeodataStatus]:
    """Refresh geodata status for a cadence bucket and update alerts."""
    active_settings = settings or get_settings()
    active_now = now or _utcnow_naive()

    all_rows = await ensure_geodata_status_rows(session)
    target_rows = [row for row in all_rows if row.cadence_bucket == cadence_bucket]

    if metadata_fetcher is None:
        client = DataGovSgMetadataClient(api_key=active_settings.data_gov_sg_api_key)
        data_client = client

        async def metadata_fetcher(dataset_id: str) -> DatasetMetadata:
            if dataset_id.startswith(_SNAPSHOT_PREFIX):
                return await _snapshot_metadata(session, dataset_id)
            return await client.fetch_metadata(dataset_id)

        should_close_client = True
    else:
        data_client = None
        should_close_client = False

    try:
        for status_row in target_rows:
            config = _FAMILY_CONFIG_BY_NAME[status_row.family]
            previous_alerts = set(status_row.active_alerts or [])
            next_alerts = set(previous_alerts)
            previous_fingerprint = status_row.schema_fingerprint

            try:
                metadata_results: list[DatasetMetadata] = []
                for dataset_id in config.dataset_ids:
                    metadata = await metadata_fetcher(dataset_id)
                    metadata_results.append(metadata)

                combined = _combine_metadata(metadata_results)
                status_row.fetched_at = active_now
                status_row.published_at = combined.published_at
                status_row.schema_fingerprint = combined.schema_fingerprint
                status_row.metadata_json = {"datasets": combined.dataset_summaries}
                status_row.last_error = None
                status_row.freshness_state = FRESHNESS_FRESH
                status_row.last_checked_at = active_now
                next_alerts.discard(ALERT_INGESTION_DEGRADED)

                if (
                    previous_fingerprint is not None
                    and previous_fingerprint != combined.schema_fingerprint
                ):
                    next_alerts.add(ALERT_SCHEMA_DRIFT)
                else:
                    next_alerts.discard(ALERT_SCHEMA_DRIFT)
            except Exception as exc:
                status_row.last_checked_at = active_now
                status_row.freshness_state = FRESHNESS_DEGRADED
                status_row.last_error = str(exc)
                next_alerts.add(ALERT_INGESTION_DEGRADED)
                logger.warning(
                    "geodata_ingestion_degraded",
                    family=status_row.family,
                    cadence_bucket=cadence_bucket,
                    error=str(exc),
                )

            _apply_stale_state(
                status_row,
                settings=active_settings,
                now=active_now,
                next_alerts=next_alerts,
            )
            status_row.active_alerts = sorted(next_alerts)
            _log_alert_transitions(
                family=status_row.family,
                previous_alerts=previous_alerts,
                next_alerts=next_alerts,
            )
            logger.info(
                "geodata_status_refreshed",
                family=status_row.family,
                cadence_bucket=cadence_bucket,
                freshness_state=status_row.freshness_state,
                alerts=status_row.active_alerts,
            )
    finally:
        if should_close_client and data_client is not None:
            await data_client.close()

    await session.flush()
    return target_rows


async def list_geodata_statuses(
    session: AsyncSession,
    *,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> list[GeodataStatus]:
    """Return all per-family geodata statuses, applying stale-state transitions."""
    active_settings = settings or get_settings()
    active_now = now or _utcnow_naive()

    statuses = await ensure_geodata_status_rows(session)
    for status_row in statuses:
        previous_alerts = set(status_row.active_alerts or [])
        next_alerts = set(previous_alerts)
        _apply_stale_state(
            status_row,
            settings=active_settings,
            now=active_now,
            next_alerts=next_alerts,
        )
        status_row.active_alerts = sorted(next_alerts)
        _log_alert_transitions(
            family=status_row.family,
            previous_alerts=previous_alerts,
            next_alerts=next_alerts,
        )

    await session.flush()
    return statuses
