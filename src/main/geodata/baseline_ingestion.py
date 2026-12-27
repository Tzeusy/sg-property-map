"""Baseline ingestion jobs for geodata source snapshots."""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from main.config.logging import get_logger
from main.geodata.adapters import GEO_DATASET_KEYS, SchemaValidationError, get_adapter
from main.geodata.source_config import (
    DatasetSourcePolicy,
    GeoSourceDefinition,
    load_geodata_source_policies,
    load_source_payload_async,
)
from main.models.geo_source_snapshot import GeoSourceSnapshot
from main.services.geocoding import OneMapTokenManager

logger = get_logger(__name__, service="geodata_baseline")

_RETRY_MAX_ATTEMPTS = 5
_RETRY_BASE_SECONDS = 1.0
_RETRY_CAP_SECONDS = 60.0
_TRANSIENT_LOAD_EXCEPTIONS = (TimeoutError, ConnectionError, OSError, httpx.TransportError)

# HTTP status codes worth retrying (request timeout, rate limit, server errors).
_TRANSIENT_HTTP_STATUS_CODES = {408, 429, 500, 502, 503, 504}
_HOST_COOLDOWN_STATUS_CODES = frozenset({403, 429})
_HOST_COOLDOWN_THRESHOLD = 2
_HOST_COOLDOWN_SECONDS = 60.0


class HostCooldownError(RuntimeError):
    """Raised when a remote host is in cooldown after repeated 429/403 responses."""


class _HostCooldownTracker:
    """Tracks per-host consecutive 429/403 responses and enforces cooldown windows."""

    def __init__(
        self,
        *,
        threshold: int = _HOST_COOLDOWN_THRESHOLD,
        cooldown_seconds: float = _HOST_COOLDOWN_SECONDS,
    ) -> None:
        self._threshold = threshold
        self._cooldown_seconds = cooldown_seconds
        self._block_counts: dict[str, int] = {}
        self._cooldown_until: dict[str, float] = {}

    def reset(self) -> None:
        self._block_counts.clear()
        self._cooldown_until.clear()

    def check(self, host: str) -> None:
        until = self._cooldown_until.get(host)
        if until is None:
            return
        remaining = until - time.monotonic()
        if remaining > 0:
            raise HostCooldownError(
                f"Host {host!r} is in cooldown for {remaining:.1f}s "
                "after repeated 429/403 responses"
            )
        self._cooldown_until.pop(host, None)

    def record_success(self, host: str) -> None:
        self._block_counts.pop(host, None)
        self._cooldown_until.pop(host, None)

    def record_block(self, host: str) -> bool:
        count = self._block_counts.get(host, 0) + 1
        if count >= self._threshold:
            self._block_counts.pop(host, None)
            self._cooldown_until[host] = time.monotonic() + self._cooldown_seconds
            return True
        self._block_counts[host] = count
        return False


_HOST_COOLDOWN = _HostCooldownTracker()
# A source that suddenly lists under half of what is published has usually broken or been cut.
_SHRINK_RATIO = 0.5
_SHRINK_MIN_RECORDS = 20
_OFFLINE_EXTRACTION_METHODS = frozenset({"fixture_json", "shapefile"})


@dataclass(slots=True, frozen=True)
class BaselineIngestionResult:
    """Result for one dataset baseline ingestion attempt."""

    dataset_key: str
    status: str
    source_name: str
    snapshot_id: int | None
    record_count: int
    schema_fingerprint: str
    payload_fingerprint: str
    message: str | None = None
    load_report: dict[str, Any] | None = None


@dataclass(slots=True, frozen=True)
class BaselineRunSummary:
    """Aggregate result from one baseline ingestion run."""

    results: tuple[BaselineIngestionResult, ...]

    @property
    def published(self) -> int:
        return sum(1 for item in self.results if item.status == "published")

    @property
    def skipped(self) -> int:
        return sum(1 for item in self.results if item.status == "skipped")

    @property
    def failed(self) -> int:
        return sum(1 for item in self.results if item.status == "failed")


def extract_unresolved_wikipedia_mall_names(summary: BaselineRunSummary) -> tuple[str, ...]:
    """Return unique unresolved Wikipedia mall names from a baseline run summary."""
    unresolved: set[str] = set()
    for result in summary.results:
        report = result.load_report
        if not isinstance(report, dict):
            continue
        wikipedia_report = report.get("wikipedia_shopping_malls")
        if not isinstance(wikipedia_report, dict):
            continue
        names = wikipedia_report.get("unresolved_names")
        if not isinstance(names, list):
            continue
        for value in names:
            if not isinstance(value, str):
                continue
            cleaned = value.strip()
            if cleaned:
                unresolved.add(cleaned)
    return tuple(sorted(unresolved, key=str.casefold))


def _resolve_lta_datamall_api_key(settings_lta_datamall_api_key: str) -> str:
    """Return the configured LTA DataMall API key from runtime settings."""
    return settings_lta_datamall_api_key.strip()


async def _resolve_onemap_themes_api_key(
    *,
    onemap_email: str,
    onemap_password: str,
) -> str:
    if not onemap_email or not onemap_password:
        return ""

    async with httpx.AsyncClient(timeout=10.0) as http_client:
        token_manager = OneMapTokenManager(
            onemap_email,
            onemap_password,
            http_client,
        )
        token = await token_manager.get_token()

    if not token:
        logger.warning("geodata_baseline_onemap_token_resolution_failed")
        return ""
    return token


def _offline_source_policy(policy: DatasetSourcePolicy) -> DatasetSourcePolicy:
    """Return the configured committed sources available to fixture-only runs."""
    offline_sources = tuple(
        source
        for source in (policy.primary, *policy.fallbacks)
        if source.extraction_method in _OFFLINE_EXTRACTION_METHODS
    )
    if not offline_sources:
        msg = f"Dataset '{policy.dataset_key}' has no offline baseline source"
        raise ValueError(msg)

    return DatasetSourcePolicy(
        dataset_key=policy.dataset_key,
        primary=offline_sources[0],
        fallbacks=offline_sources[1:],
    )


def _without_samples(policy: DatasetSourcePolicy) -> DatasetSourcePolicy:
    real = tuple(source for source in policy.fallbacks if not source.sample)
    return DatasetSourcePolicy(policy.dataset_key, policy.primary, real)


async def _check_not_shrunk(session: AsyncSession, dataset_key: str, count: int) -> None:
    """Refuse a list that lost over half its records, so the published one stays in use."""
    published = await _get_latest_published_snapshot(
        session, dataset_key=dataset_key, source_name=None
    )
    if (
        published
        and published.record_count >= _SHRINK_MIN_RECORDS
        and count < published.record_count * _SHRINK_RATIO
    ):
        raise ValueError(
            f"{count} records against {published.record_count} published; "
            "pass --accept-smaller if that is right"
        )


async def run_baseline_ingestion(
    session: AsyncSession,
    *,
    dataset_keys: list[str] | None = None,
    config_path: Path | None = None,
    api_key: str | None = None,
    accept_smaller: bool = False,
) -> BaselineRunSummary:
    """Run baseline ingestion for requested datasets.

    When *api_key* is ``None``, per-source API keys are resolved from
    application settings: ``data_gov_sg_api_key`` and ``lta_datamall_api_key``
    come directly from settings, while OneMap themes uses a short-lived token
    resolved from ``ONEMAP_EMAIL`` / ``ONEMAP_PASSWORD``. Pass an empty string
    to force fixture-only mode for all sources (useful in tests and CI). That
    path selects only configured committed ``fixture_json`` and ``shapefile``
    sources.
    """
    policies = load_geodata_source_policies(config_path)
    selected_keys = _resolve_dataset_keys(dataset_keys)

    data_gov_sg_api_key: str | None = None
    lta_datamall_api_key: str | None = None
    onemap_themes_api_key: str | None = None

    if api_key is None:
        from main.config.settings import get_settings

        settings = get_settings()
        data_gov_sg_api_key = settings.data_gov_sg_api_key
        lta_datamall_api_key = _resolve_lta_datamall_api_key(settings.lta_datamall_api_key)
        onemap_email = settings.onemap_email.strip()
        onemap_password = settings.onemap_password.strip()
        onemap_themes_api_key = await _resolve_onemap_themes_api_key(
            onemap_email=onemap_email,
            onemap_password=onemap_password,
        )
    else:
        # Explicit key provided: use it uniformly for all sources (legacy / test path).
        data_gov_sg_api_key = api_key
        lta_datamall_api_key = api_key
        onemap_themes_api_key = api_key

    fixture_only = api_key == ""
    results: list[BaselineIngestionResult] = []
    for dataset_key in selected_keys:
        policy = policies[dataset_key]
        policy = _offline_source_policy(policy) if fixture_only else _without_samples(policy)
        result = await ingest_dataset_baseline(
            session,
            dataset_key=dataset_key,
            policy=policy,
            data_gov_sg_api_key=data_gov_sg_api_key,
            lta_datamall_api_key=lta_datamall_api_key,
            onemap_themes_api_key=onemap_themes_api_key,
            accept_smaller=accept_smaller,
        )
        results.append(result)

    return BaselineRunSummary(results=tuple(results))


def _select_api_key_for_source(
    source: GeoSourceDefinition,
    *,
    data_gov_sg_api_key: str,
    lta_datamall_api_key: str,
    onemap_themes_api_key: str = "",
) -> str:
    """Return the correct API key for *source* based on its extraction method."""
    match source.extraction_method:
        case "data_gov_sg_api":
            return data_gov_sg_api_key
        case "lta_datamall_api":
            return lta_datamall_api_key
        case "onemap_themes_api":
            return onemap_themes_api_key
        case _:
            # fixture_json, shapefile, and any future non-API methods need no key.
            return ""


async def ingest_dataset_baseline(
    session: AsyncSession,
    *,
    dataset_key: str,
    policy: DatasetSourcePolicy,
    api_key: str = "",
    data_gov_sg_api_key: str = "",
    lta_datamall_api_key: str = "",
    onemap_themes_api_key: str = "",
    accept_smaller: bool = False,
) -> BaselineIngestionResult:
    """Ingest one dataset baseline from configured source payload.

    Key resolution priority:
    - If *data_gov_sg_api_key*, *lta_datamall_api_key*, or
      *onemap_themes_api_key* are provided, they are used for the
      corresponding extraction methods.
    - If only the legacy *api_key* is provided (non-empty), it is used for all
      API-backed sources uniformly.
    - When all are empty, API-backed primaries will fail and fixture fallbacks
      will be used.
    """
    # Merge legacy api_key into per-source keys when the dedicated key is absent.
    effective_data_gov_key = data_gov_sg_api_key or api_key
    effective_lta_key = lta_datamall_api_key or api_key
    effective_onemap_key = onemap_themes_api_key or api_key

    candidate_sources = (policy.primary, *policy.fallbacks)
    fallback_used = False
    final_failure: BaselineIngestionResult | None = None

    for source in candidate_sources:
        adapter = get_adapter(source.adapter)
        fetched_at = datetime.now(UTC).replace(tzinfo=None)
        source_load_report: dict[str, Any] = {}

        source_api_key = _select_api_key_for_source(
            source,
            data_gov_sg_api_key=effective_data_gov_key,
            lta_datamall_api_key=effective_lta_key,
            onemap_themes_api_key=effective_onemap_key,
        )

        try:
            payload = await _load_source_payload_with_retry(
                source,
                api_key=source_api_key,
                session=session,
                load_report=source_load_report,
            )
            payload_fingerprint = compute_payload_fingerprint(payload)
            parsed = adapter.parse(payload)
            if not accept_smaller:
                await _check_not_shrunk(session, dataset_key, parsed.record_count)
        except SchemaValidationError as exc:
            payload_fingerprint = compute_payload_fingerprint(
                [{"error": str(exc), "source": source.source_name}]
            )
            schema_fingerprint = compute_schema_fingerprint(exc.schema_fields)
            final_failure = await _persist_failed_snapshot(
                session,
                dataset_key=dataset_key,
                source=source,
                fetched_at=fetched_at,
                schema_fingerprint=schema_fingerprint,
                payload_fingerprint=payload_fingerprint,
                schema_fields=exc.schema_fields,
                required_fields=exc.missing_fields,
                failure_reason=str(exc),
                load_report=source_load_report,
            )
            logger.warning(
                "geodata_baseline_source_failed",
                dataset_key=dataset_key,
                source_name=source.source_name,
                reason=str(exc),
                fallback_remaining=source is not candidate_sources[-1],
            )
            fallback_used = True
            continue
        except Exception as exc:
            payload_fingerprint = compute_payload_fingerprint(
                [{"error": str(exc), "source": source.source_name}]
            )
            schema_fingerprint = compute_schema_fingerprint({"payload": []})
            final_failure = await _persist_failed_snapshot(
                session,
                dataset_key=dataset_key,
                source=source,
                fetched_at=fetched_at,
                schema_fingerprint=schema_fingerprint,
                payload_fingerprint=payload_fingerprint,
                schema_fields={"payload": []},
                required_fields={"payload": []},
                failure_reason=str(exc),
                load_report=source_load_report,
            )
            logger.warning(
                "geodata_baseline_source_failed",
                dataset_key=dataset_key,
                source_name=source.source_name,
                reason=str(exc),
                fallback_remaining=source is not candidate_sources[-1],
            )
            fallback_used = True
            continue

        schema_fingerprint = compute_schema_fingerprint(parsed.schema_fields)
        latest_published = await _get_latest_published_snapshot(
            session,
            dataset_key=dataset_key,
            source_name=source.source_name,
        )

        if (
            latest_published
            and latest_published.payload_fingerprint == payload_fingerprint
            and latest_published.schema_fingerprint == schema_fingerprint
        ):
            message = "unchanged payload and schema"
            if fallback_used:
                message = f"fallback source used: {message}"
            return BaselineIngestionResult(
                dataset_key=dataset_key,
                status="skipped",
                source_name=source.source_name,
                snapshot_id=latest_published.id,
                record_count=latest_published.record_count,
                schema_fingerprint=schema_fingerprint,
                payload_fingerprint=payload_fingerprint,
                message=message,
                load_report=source_load_report or None,
            )

        schema_changed = bool(
            latest_published and latest_published.schema_fingerprint != schema_fingerprint
        )

        published = GeoSourceSnapshot(
            dataset_key=dataset_key,
            source_name=source.source_name,
            adapter_name=source.adapter,
            extraction_method=source.extraction_method,
            status="published",
            schema_fingerprint=schema_fingerprint,
            payload_fingerprint=payload_fingerprint,
            schema_fields=parsed.schema_fields,
            required_fields=parsed.required_fields,
            record_count=parsed.record_count,
            normalized_payload=parsed.normalized_payload,
            fetched_at=fetched_at,
            published_at=fetched_at,
            schema_changed=schema_changed,
            previous_schema_fingerprint=(
                latest_published.schema_fingerprint if schema_changed and latest_published else None
            ),
            failure_reason=None,
        )
        session.add(published)
        await session.flush()

        message: str | None = None
        if schema_changed:
            message = "schema changed"
        if fallback_used:
            message = (
                f"fallback source used ({source.source_name})"
                if message is None
                else f"{message}; fallback source used ({source.source_name})"
            )

        return BaselineIngestionResult(
            dataset_key=dataset_key,
            status="published",
            source_name=source.source_name,
            snapshot_id=published.id,
            record_count=published.record_count,
            schema_fingerprint=schema_fingerprint,
            payload_fingerprint=payload_fingerprint,
            message=message,
            load_report=source_load_report or None,
        )

    if final_failure is not None:
        return final_failure

    msg = f"All configured sources failed for dataset '{dataset_key}'"
    raise RuntimeError(msg)


async def _get_latest_published_snapshot(
    session: AsyncSession,
    *,
    dataset_key: str,
    source_name: str | None,
) -> GeoSourceSnapshot | None:
    stmt: Select[tuple[GeoSourceSnapshot]] = (
        select(GeoSourceSnapshot)
        .where(
            GeoSourceSnapshot.dataset_key == dataset_key,
            GeoSourceSnapshot.status == "published",
        )
        .order_by(GeoSourceSnapshot.published_at.desc(), GeoSourceSnapshot.id.desc())
        .limit(1)
    )
    if source_name is not None:
        stmt = stmt.where(GeoSourceSnapshot.source_name == source_name)
    return (await session.execute(stmt)).scalar_one_or_none()


def compute_schema_fingerprint(schema_fields: dict[str, list[str]]) -> str:
    """Return deterministic fingerprint for source schema fields."""
    digest_input = json.dumps(schema_fields, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(digest_input.encode("utf-8")).hexdigest()


def compute_payload_fingerprint(payload: dict[str, object] | list[dict[str, object]]) -> str:
    """Return deterministic fingerprint for normalized source payloads."""
    digest_input = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(digest_input.encode("utf-8")).hexdigest()


def _resolve_dataset_keys(dataset_keys: list[str] | None) -> tuple[str, ...]:
    if not dataset_keys:
        return GEO_DATASET_KEYS

    if "all" in dataset_keys:
        return GEO_DATASET_KEYS

    unknown = sorted(set(dataset_keys) - set(GEO_DATASET_KEYS))
    if unknown:
        msg = f"Unknown dataset key(s): {', '.join(unknown)}"
        raise ValueError(msg)

    ordered = [key for key in GEO_DATASET_KEYS if key in set(dataset_keys)]
    return tuple(ordered)


async def _persist_failed_snapshot(
    session: AsyncSession,
    *,
    dataset_key: str,
    source: GeoSourceDefinition,
    fetched_at: datetime,
    schema_fingerprint: str,
    payload_fingerprint: str,
    schema_fields: dict[str, list[str]],
    required_fields: dict[str, list[str]],
    failure_reason: str,
    load_report: dict[str, Any] | None = None,
) -> BaselineIngestionResult:
    failed = GeoSourceSnapshot(
        dataset_key=dataset_key,
        source_name=source.source_name,
        adapter_name=source.adapter,
        extraction_method=source.extraction_method,
        status="failed",
        schema_fingerprint=schema_fingerprint,
        payload_fingerprint=payload_fingerprint,
        schema_fields=schema_fields,
        required_fields=required_fields,
        record_count=0,
        normalized_payload=None,
        fetched_at=fetched_at,
        published_at=None,
        schema_changed=False,
        previous_schema_fingerprint=None,
        failure_reason=failure_reason,
    )
    session.add(failed)
    await session.flush()
    return BaselineIngestionResult(
        dataset_key=dataset_key,
        status="failed",
        source_name=source.source_name,
        snapshot_id=failed.id,
        record_count=0,
        schema_fingerprint=schema_fingerprint,
        payload_fingerprint=payload_fingerprint,
        message=failure_reason,
        load_report=load_report or None,
    )


_HOST_BY_EXTRACTION_METHOD: dict[str, str] = {
    "data_gov_sg_api": "api-open.data.gov.sg",
    "lta_datamall_api": "datamall2.mytransport.sg",
    "onemap_themes_api": "www.onemap.gov.sg",
    "wikipedia_shopping_malls": "en.wikipedia.org",
    "wikipedia_hospitals": "en.wikipedia.org",
}


def _source_host(
    source: GeoSourceDefinition,
    exc: httpx.HTTPStatusError | None = None,
) -> str:
    if exc is not None and exc.request is not None and exc.request.url.host:
        return exc.request.url.host.lower()
    return _HOST_BY_EXTRACTION_METHOD.get(source.extraction_method, source.source_name)


def _parse_retry_after_seconds(header_value: str | None) -> float | None:
    if not header_value:
        return None
    cleaned = header_value.strip()
    if not cleaned:
        return None
    try:
        return max(_RETRY_BASE_SECONDS, min(_RETRY_CAP_SECONDS, float(cleaned)))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        delta = (dt - datetime.now(UTC)).total_seconds()
        return max(_RETRY_BASE_SECONDS, min(_RETRY_CAP_SECONDS, delta))
    except (TypeError, ValueError):
        return None


def _bounded_backoff_seconds(attempt: int, *, retry_after: str | None = None) -> float:
    parsed_retry = _parse_retry_after_seconds(retry_after)
    if parsed_retry is not None:
        return parsed_retry
    base = min(_RETRY_CAP_SECONDS, _RETRY_BASE_SECONDS * (2 ** (attempt - 1)))
    jittered = base + random.uniform(0.0, 1.0)
    return max(_RETRY_BASE_SECONDS, min(_RETRY_CAP_SECONDS, jittered))


async def _load_source_payload_with_retry(
    source: GeoSourceDefinition,
    *,
    api_key: str = "",
    session: AsyncSession | None = None,
    load_report: dict[str, Any] | None = None,
) -> dict[str, object] | list[dict[str, object]]:
    host = _source_host(source)
    _HOST_COOLDOWN.check(host)

    last_error: Exception | None = None
    for attempt in range(1, _RETRY_MAX_ATTEMPTS + 1):
        try:
            payload = await load_source_payload_async(
                source,
                api_key=api_key,
                session=session,
                load_report=load_report,
            )
            _HOST_COOLDOWN.record_success(host)
            return payload
        except _TRANSIENT_LOAD_EXCEPTIONS as exc:
            last_error = exc
            if attempt >= _RETRY_MAX_ATTEMPTS:
                break
            delay = _bounded_backoff_seconds(attempt)
            logger.warning(
                "geodata_baseline_load_retry",
                source_name=source.source_name,
                attempt=attempt,
                max_attempts=_RETRY_MAX_ATTEMPTS,
                delay_seconds=round(delay, 3),
                error=str(exc) or type(exc).__name__,
            )
            await asyncio.sleep(delay)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            error_host = _source_host(source, exc)
            if status in _HOST_COOLDOWN_STATUS_CODES:
                cooled_down = _HOST_COOLDOWN.record_block(error_host)
                if error_host != host:
                    cooled_down = _HOST_COOLDOWN.record_block(host) or cooled_down
                if cooled_down:
                    logger.warning(
                        "geodata_baseline_host_cooldown_triggered",
                        source_name=source.source_name,
                        host=error_host,
                        status_code=status,
                        cooldown_seconds=_HOST_COOLDOWN_SECONDS,
                    )
                    raise
            if status not in _TRANSIENT_HTTP_STATUS_CODES:
                raise
            last_error = exc
            if attempt >= _RETRY_MAX_ATTEMPTS:
                break
            delay = _bounded_backoff_seconds(
                attempt,
                retry_after=exc.response.headers.get("Retry-After"),
            )
            logger.warning(
                "geodata_baseline_load_retry",
                source_name=source.source_name,
                attempt=attempt,
                max_attempts=_RETRY_MAX_ATTEMPTS,
                delay_seconds=round(delay, 3),
                error=str(exc),
            )
            await asyncio.sleep(delay)
        except Exception:
            raise

    if last_error is None:
        msg = f"unable to load payload for source '{source.source_name}'"
        raise RuntimeError(msg)
    raise last_error
